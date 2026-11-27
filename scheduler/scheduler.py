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
    _phase: str = field(default="", repr=False)

    # ---------- 触发计算 ----------
    def _last_run_dt(self) -> datetime | None:
        if not self.last_run:
            return None
        try:
            return datetime.fromisoformat(self.last_run)
        except ValueError:
            return None

    def next_run(self) -> datetime | None:
        """返回下一次应触发的时刻。

        对 daily/once：若槽位已到且尚未执行（含 2 分钟宽限），返回该槽位时刻
        （可能 ≤ now），调度循环用 nxt <= now 触发。已执行过则推到下一周期。
        旧实现用 ``t <= now → +1 day`` 再判断 ``nxt <= now``，导致每日任务永远不触发。
        """
        now = datetime.now()
        grace = timedelta(minutes=2)
        try:
            if self.trigger_type == DAILY:
                hh, mm = map(int, self.trigger_time.split(":"))
                t = now.replace(hour=hh % 24, minute=mm % 60, second=0, microsecond=0)
                last = self._last_run_dt()
                if last is not None and last >= t:
                    return t + timedelta(days=1)
                if t > now:
                    return t
                # 已过点：宽限内且本槽未跑 → 立刻到期；否则改明天
                if now - t <= grace:
                    return t
                return t + timedelta(days=1)
            if self.trigger_type == ONCE:
                if not self.trigger_date:
                    return None
                hh, mm = map(int, self.trigger_time.split(":"))
                t = datetime.strptime(self.trigger_date, "%Y-%m-%d").replace(
                    hour=hh % 24, minute=mm % 60, second=0, microsecond=0)
                last = self._last_run_dt()
                if last is not None and last >= t:
                    return None  # 已执行过
                if t > now:
                    return t
                if now - t <= grace:
                    return t
                return None  # 错过且超出宽限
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
        d = asdict(self)
        d.pop("_running", None)
        d.pop("_phase", None)
        return d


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
    @staticmethod
    def _migrate_actions(actions: list) -> tuple[list, bool]:
        """旧 shell+restart/launch bat → restart_game/launch_game；必要时插入 click_until。"""
        changed = False
        out = []
        for step in actions or []:
            aid = step.get("action")
            params = dict(step.get("params") or {})
            if aid == "shell":
                cmd = str(params.get("command", "")).replace("/", "\\").lower()
                if "restart_game.bat" in cmd:
                    out.append({"action": "restart_game",
                                "params": {"region": "", "kill_wait_sec": 5, "wait_window_sec": 90}})
                    changed = True
                    continue
                if "launch_game.bat" in cmd:
                    out.append({"action": "launch_game",
                                "params": {"region": "", "wait_window_sec": 90}})
                    changed = True
                    continue
            out.append({"action": aid, "params": params})

        # restart/launch 后若直接 start_script 且没有 click_until，插入一点 retry
        final = []
        for i, step in enumerate(out):
            final.append(step)
            nxt = out[i + 1] if i + 1 < len(out) else None
            if (step.get("action") in ("restart_game", "launch_game")
                    and nxt and nxt.get("action") == "start_script"):
                final.append({"action": "click_until", "params": {
                    "image": "retry.png", "timeout_sec": 120, "interval_sec": 0.1}})
                changed = True
            if (step.get("action") in ("restart_game", "launch_game")
                    and nxt and nxt.get("action") == "wait_sec"
                    and i + 2 < len(out) and out[i + 2].get("action") == "start_script"):
                # wait_sec 后直接 start：在 wait 与 start 之间后面再处理；这里不重复插
                pass
        # 第二遍：focus/wait 后接 start_script、中间无 click_until 时补上
        has_click = any(s.get("action") == "click_until" for s in final)
        has_restart = any(s.get("action") in ("restart_game", "launch_game") for s in final)
        if has_restart and not has_click:
            injected = []
            for step in final:
                if step.get("action") == "start_script":
                    injected.append({"action": "click_until", "params": {
                        "image": "retry.png", "timeout_sec": 120, "interval_sec": 0.1}})
                    changed = True
                injected.append(step)
            final = injected
        return final, changed

    def load(self):
        self.tasks.clear()
        migrated = False
        if os.path.exists(self.tasks_path):
            try:
                with open(self.tasks_path, encoding="utf-8") as f:
                    raw = json.load(f)
                for d in raw:
                    d.pop("_running", None)
                    actions, ch = self._migrate_actions(d.get("actions") or [])
                    if ch:
                        d["actions"] = actions
                        migrated = True
                    self.tasks.append(Task(**{k: v for k, v in d.items()
                                              if k in Task.__dataclass_fields__}))
            except (OSError, json.JSONDecodeError, TypeError) as e:
                self.logger.error(f"tasks.json 读取失败：{e}")
        if migrated:
            self.logger.info("已自动迁移旧 shell/bat 游戏动作为 restart_game/launch_game")
            self.save()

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
    # 立即试跑时跳过这些收尾动作，避免卡在 wait_until 02:30
    _TEST_SKIP = frozenset({"wait_until", "lock_desktop", "stop_script"})

    def run_now(self, task_id: str, test_mode: bool = False):
        task = self.get(task_id)
        if task is None:
            return
        if task._running:
            self.logger.warn(f"任务仍在执行，先请求取消：{task.name}")
            self.cancel(task_id)
            # 最多等 8s 让 wait_until / click_until 退出
            for _ in range(80):
                if not task._running:
                    break
                time.sleep(0.1)
            if task._running:
                self.logger.error(f"任务未能及时取消，放弃本次试跑：{task.name}")
                return
        threading.Thread(target=self._execute, args=(task, test_mode), daemon=True,
                         name=f"task-{task.id}").start()

    def cancel(self, task_id: str):
        flag = self._cancel_flags.get(task_id)
        if flag:
            flag.set()
            self.logger.warn(f"已请求取消任务：{self.get(task_id).name if self.get(task_id) else task_id}")

    def _execute(self, task: Task, test_mode: bool = False):
        task._running = True
        cancel = threading.Event()
        self._cancel_flags[task.id] = cancel
        ctx = ActionContext(self._ctx_base.state, self._ctx_base.runner,
                            self._ctx_base.projects, self._ctx_base.logger,
                            self._ctx_base.config, cancel=cancel)
        result = "完成"
        mode = "试跑" if test_mode else "任务"
        self.logger.info(f"▶ {mode}开始：{task.name}（{len(task.actions)} 个动作）")
        self._notify(task.id, "started")
        try:
            for step in task.actions:
                if cancel.is_set():
                    result = "已取消"
                    break
                action_id = step.get("action")
                if test_mode and action_id in self._TEST_SKIP:
                    self.logger.info(f"  ▸ （试跑跳过）{action_id}")
                    continue
                spec = REGISTRY.get(action_id)
                if spec is None:
                    self.logger.error(f"未知动作：{action_id}，跳过")
                    continue
                params = dict(step.get("params", {}))
                task._phase = spec.label
                self._notify(task.id, "phase")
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
            task._phase = ""
            task.last_run = datetime.now().isoformat(timespec="seconds")
            task.last_result = result
            self._cancel_flags.pop(task.id, None)
            self.save()
            self.history.insert(0, {"task": task.name, "time": task.last_run,
                                    "result": result})
            del self.history[60:]
            self.logger.info(f"■ {mode}结束：{task.name} → {result}")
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
        # 旧 Timer.py：0:00 + is_asia=False → 国服
        "key": "overnight_cn",
        "label": "国服过夜（0:00 重启 cn-northwest-1 → 挂机 → 2:30）",
        "make": lambda: Task(
            name="国服挂机", trigger_type=DAILY, trigger_time="00:00",
            actions=[
                {"action": "unlock_desktop", "params": {}},
                {"action": "restart_game", "params": {
                    "region": "cn-northwest-1", "kill_wait_sec": 5, "wait_window_sec": 90}},
                {"action": "focus_window", "params": {}},
                {"action": "click_until", "params": {
                    "image": "retry.png", "timeout_sec": 120, "interval_sec": 0.1}},
                {"action": "start_script", "params": {"project": "party_animals"}},
                {"action": "wait_until", "params": {
                    "time": "02:30", "end_when_script_stops": True}},
                {"action": "stop_script", "params": {}},
                {"action": "lock_desktop", "params": {}},
            ]),
    },
    {
        # 旧 TimerNoon.py：1:15 + is_asia=True → 亚服
        "key": "midnight_asia",
        "label": "亚服午夜（1:15 重启 ap-northeast-1 → 挂机 → 2:30）",
        "make": lambda: Task(
            name="亚服挂机", trigger_type=DAILY, trigger_time="01:15",
            actions=[
                {"action": "unlock_desktop", "params": {}},
                {"action": "restart_game", "params": {
                    "region": "ap-northeast-1", "kill_wait_sec": 5, "wait_window_sec": 90}},
                {"action": "focus_window", "params": {}},
                {"action": "click_until", "params": {
                    "image": "retry.png", "timeout_sec": 120, "interval_sec": 0.1}},
                {"action": "start_script", "params": {"project": "party_animals"}},
                {"action": "wait_until", "params": {
                    "time": "02:30", "end_when_script_stops": True}},
                {"action": "stop_script", "params": {}},
                {"action": "lock_desktop", "params": {}},
            ]),
    },
    {
        "key": "start_only",
        "label": "仅启动脚本（等同 F8，方便试跑）",
        "make": lambda: Task(
            name="仅启动脚本", trigger_type=DAILY, trigger_time="12:00",
            actions=[
                {"action": "start_script", "params": {"project": "party_animals"}},
            ]),
    },
]
