"""调度引擎：tasks.json 持久化 + 每秒轮询触发 + 每任务独立工作线程。"""
import json
import os
import threading
import time
import uuid
from dataclasses import dataclass, field, asdict
from datetime import datetime, timedelta

from core.state import Topic
from .actions import REGISTRY, ActionContext, AbortTask

DAILY = "daily"        # 每日 HH:MM
ONCE = "once"          # 一次性（日期 + 时刻）
INTERVAL = "interval"  # 每隔 N 秒

TRIGGER_LABELS = {DAILY: "每日", ONCE: "单次", INTERVAL: "间隔循环"}


@dataclass
class Task:
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])
    name: str = "新任务"
    enabled: bool = True
    trigger_type: str = DAILY
    trigger_time: str = "00:00"     # daily / once 的 HH:MM
    trigger_date: str = ""          # once 的 YYYY-MM-DD
    interval_sec: int = 3600        # interval 的秒数
    actions: list = field(default_factory=list)   # [{"action": id, "params": {...}}]
    created_at: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    last_run: str = ""
    last_result: str = ""
    # 运行期字段（不序列化）
    _running: bool = field(default=False, repr=False)

    # ---------- 触发计算 ----------
    def next_run(self) -> datetime | None:
        now = datetime.now()
        try:
            if self.trigger_type == DAILY:
                hh, mm = map(int, self.trigger_time.split(":"))
                t = now.replace(hour=hh % 24, minute=mm % 60, second=0, microsecond=0)
                if t <= now:
                    t += timedelta(days=1)
                return t
            if self.trigger_type == ONCE:
                if not self.trigger_date:
                    return None
                hh, mm = map(int, self.trigger_time.split(":"))
                t = datetime.strptime(self.trigger_date, "%Y-%m-%d").replace(
                    hour=hh % 24, minute=mm % 60, second=0, microsecond=0)
                return t if t > now else None
            if self.trigger_type == INTERVAL:
                anchor = datetime.fromisoformat(self.last_run) if self.last_run \
                    else datetime.fromisoformat(self.created_at)
                nxt = anchor + timedelta(seconds=max(30, self.interval_sec))
                while nxt <= now:
                    nxt += timedelta(seconds=max(30, self.interval_sec))
                return nxt
        except (ValueError, TypeError):
            return None
        return None

    def summary(self) -> str:
        if self.trigger_type == DAILY:
            return f"每日 {self.trigger_time}"
        if self.trigger_type == ONCE:
            return f"单次 {self.trigger_date} {self.trigger_time}"
        sec = max(30, self.interval_sec)
        unit = f"{sec // 86400}天" if sec >= 86400 else (
            f"{sec // 3600}小时" if sec >= 3600 else f"{sec // 60}分钟" if sec >= 60 else f"{sec}秒")
        return f"每 {unit}"
    def to_dict(self) -> dict:
        return asdict(self)


class Scheduler:
    """后台线程每秒检查触发；任务执行在独立线程，互不阻塞。"""

    def __init__(self, app_state, runner, project_manager, logger, app_config, tasks_path: str):
        self.state = app_state
        self.logger = logger
        self.tasks_path = tasks_path
        self.tasks: list[Task] = []
        self._lock = threading.RLock()
        self._cancel_flags: dict[str, threading.Event] = {}
        self.history: list[dict] = []       # 最近 N 条执行记录（内存）
        self._ctx_base = ActionContext(app_state, runner, project_manager, logger, app_config)
        self._stop = threading.Event()
        self.load()
        self._thread = threading.Thread(target=self._loop, name="scheduler", daemon=True)
        self._thread.start()

    # ---------- 持久化 ----------
    def load(self):
        self.tasks.clear()
        if os.path.exists(self.tasks_path):
            try:
                with open(self.tasks_path, encoding="utf-8") as f:
                    raw = json.load(f)
                for d in raw:
                    d.pop("_running", None)
                    self.tasks.append(Task(**{k: v for k, v in d.items()
                                              if k in Task.__dataclass_fields__}))
            except (OSError, json.JSONDecodeError, TypeError) as e:
                self.logger.error(f"tasks.json 读取失败：{e}")

    def save(self):
        with self._lock:
            data = [t.to_dict() for t in self.tasks]
        try:
            with open(self.tasks_path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except OSError as e:
            self.logger.error(f"tasks.json 写入失败：{e}")

    # ---------- 任务管理 ----------
    def add(self, task: Task):
        with self._lock:
            self.tasks.append(task)
        self.save()
        self._notify()

    def update(self, task: Task):
        with self._lock:
            for i, t in enumerate(self.tasks):
                if t.id == task.id:
                    self.tasks[i] = task
                    break
            else:
                self.tasks.append(task)
        self.save()
        self._notify()

    def remove(self, task_id: str):
        with self._lock:
            self.tasks = [t for t in self.tasks if t.id != task_id]
        self.save()
        self._notify()

    def get(self, task_id: str) -> Task | None:
        with self._lock:
            for t in self.tasks:
                if t.id == task_id:
                    return t
        return None

    def running_task_ids(self) -> set:
        with self._lock:
            return {t.id for t in self.tasks if t._running}

    # ---------- 执行 ----------
    def run_now(self, task_id: str):
        task = self.get(task_id)
        if task is None:
            return
        if task._running:
            self.logger.warn(f"任务正在执行中：{task.name}")
            return
        threading.Thread(target=self._execute, args=(task,), daemon=True,
                         name=f"task-{task.id}").start()

    def cancel(self, task_id: str):
        flag = self._cancel_flags.get(task_id)
        if flag:
            flag.set()
            self.logger.warn(f"已请求取消任务：{self.get(task_id).name if self.get(task_id) else task_id}")

    def _execute(self, task: Task):
        task._running = True
        cancel = threading.Event()
        self._cancel_flags[task.id] = cancel
        ctx = ActionContext(self._ctx_base.state, self._ctx_base.runner,
                            self._ctx_base.projects, self._ctx_base.logger,
                            self._ctx_base.config, cancel=cancel)
        result = "完成"
        self.logger.info(f"▶ 任务开始：{task.name}（{len(task.actions)} 个动作）")
        self._notify(task.id, "started")
        try:
            for step in task.actions:
                if cancel.is_set():
                    result = "已取消"
                    break
                action_id = step.get("action")
                spec = REGISTRY.get(action_id)
                if spec is None:
                    self.logger.error(f"未知动作：{action_id}，跳过")
                    continue
                params = dict(step.get("params", {}))
                self.logger.info(f"  ▸ {spec.label} {params if params else ''}")
                try:
                    spec.func(ctx, params)
                except AbortTask as e:
                    result = f"中止：{e}"
                    break
                except Exception as e:
                    result = f"失败：{e}"
                    self.logger.error(f"  动作出错（{spec.label}）：{e}")
                    break
        finally:
            task._running = False
            task.last_run = datetime.now().isoformat(timespec="seconds")
            task.last_result = result
            self._cancel_flags.pop(task.id, None)
            self.save()
            self.history.insert(0, {"task": task.name, "time": task.last_run,
                                    "result": result})
            del self.history[60:]
            self.logger.info(f"■ 任务结束：{task.name} → {result}")
            self._notify(task.id, "finished")

    # ---------- 轮询 ----------
    def _loop(self):
        while not self._stop.is_set():
            now = datetime.now()
            for task in list(self.tasks):
                if not task.enabled or task._running:
                    continue
                nxt = task.next_run()
                if nxt is not None and nxt <= now:
                    self.run_now(task.id)
            time.sleep(1)

    def shutdown(self):
        self._stop.set()

    def _notify(self, task_id: str = "", phase: str = "changed"):
        self.state.publish(Topic.SCHED, task_id=task_id, phase=phase)


# ---------- 旧 Timer.py / TimerNoon.py 等价模板 ----------
TEMPLATES = [
    {
        "key": "overnight",
        "label": "过夜挂机（0:00 重启游戏→挂机→2:30 锁屏）",
        "make": lambda: Task(
            name="过夜挂机", trigger_type=DAILY, trigger_time="00:00",
            actions=[
                {"action": "unlock_desktop", "params": {}},
                {"action": "shell", "params": {
                    "command": "projects\\party_animals\\scripts\\restart_game.bat",
                    "args": "", "workdir": "", "hidden": True,
                    "timeout_sec": 300, "on_fail": "abort"}},
                {"action": "wait_sec", "params": {"seconds": 90}},
                {"action": "focus_window", "params": {}},
                {"action": "start_script", "params": {"project": "party_animals"}},
                {"action": "wait_until", "params": {"time": "02:30"}},
                {"action": "stop_script", "params": {}},
                {"action": "lock_desktop", "params": {}},
            ]),
    },
    {
        "key": "midnight",
        "label": "午夜挂机（1:15 启动→2:30 收工锁屏）",
        "make": lambda: Task(
            name="午夜挂机", trigger_type=DAILY, trigger_time="01:15",
            actions=[
                {"action": "unlock_desktop", "params": {}},
                {"action": "shell", "params": {
                    "command": "projects\\party_animals\\scripts\\launch_game.bat",
                    "hidden": True, "timeout_sec": 120, "on_fail": "continue"}},
                {"action": "wait_sec", "params": {"seconds": 90}},
                {"action": "focus_window", "params": {}},
                {"action": "start_script", "params": {"project": "party_animals"}},
                {"action": "wait_until", "params": {"time": "02:30"}},
                {"action": "stop_script", "params": {}},
                {"action": "lock_desktop", "params": {}},
            ]),
    },
    {
        "key": "bat_only",
        "label": "纯 bat/命令定时执行（示例）",
        "make": lambda: Task(
            name="定时执行脚本", trigger_type=DAILY, trigger_time="06:00",
            actions=[
                {"action": "shell", "params": {
                    "command": "projects\\party_animals\\scripts\\launch_game.bat",
                    "hidden": True, "timeout_sec": 600, "on_fail": "continue"}},
            ]),
    },
]
