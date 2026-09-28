"""全局应用状态 + 观察者总线。

core 层各模块通过 AppState.publish() 发事件，UI 层订阅后转发为 Qt 信号。
回调会在发布线程被直接调用，必须快速返回且线程安全（UI 侧用队列桥接）。
"""
import threading
import time
from typing import Callable, Dict, Any


class Topic:
    LOG = "log"            # 日志行 {level, msg, ts}
    RUNNING = "running"    # 脚本运行状态变化 {running, source}
    STATUS = "status"      # 当前执行位置 {event, line}
    STATS = "stats"        # 计数 {click_count, rounds, elapsed}
    PROJECT = "project"    # 当前项目切换 {project_id}
    SCHED = "scheduler"    # 定时任务状态 {task_id, phase, detail}


class AppState:
    def __init__(self):
        self._lock = threading.RLock()
        self._subs: list = []

        self.running = False            # 自动化脚本是否在跑
        self.mutex = False              # 主事件持有鼠标时挂起防挂机点击
        self.current_event = ""
        self.current_line = ""
        self.click_count = 0
        self.rounds = 0                 # main 事件完成轮数
        self.started_at: float | None = None
        self.current_project_id = ""

    # ---------- 订阅 ----------
    def subscribe(self, cb: Callable[[str, Dict[str, Any]], None]):
        with self._lock:
            self._subs.append(cb)

    def publish(self, topic: str, **payload):
        with self._lock:
            subs = list(self._subs)
        payload["topic"] = topic
        for cb in subs:
            try:
                cb(topic, payload)
            except Exception:
                pass  # 订阅者异常不允许影响引擎

    # ---------- 状态更新 ----------
    def set_running(self, value: bool, source: str = "ui"):
        with self._lock:
            if self.running == value:
                return
            self.running = value
            if value:
                self.started_at = time.time()
                self.click_count = 0
                self.rounds = 0
            else:
                self.mutex = False
                self.current_event = ""
                self.current_line = ""
        self.publish(Topic.RUNNING, running=value, source=source)

    def set_mutex(self, value: bool):
        with self._lock:
            self.mutex = value

    def set_status(self, event: str = None, line: str = None):
        with self._lock:
            if event is not None:
                self.current_event = event
            if line is not None:
                self.current_line = line
            payload = {"event": self.current_event, "line": self.current_line,
                       "click_count": self.click_count, "rounds": self.rounds}
        self.publish(Topic.STATUS, **payload)

    def add_click(self, n: int = 1):
        with self._lock:
            self.click_count += n
            payload = {"event": self.current_event, "line": self.current_line,
                       "click_count": self.click_count, "rounds": self.rounds}
        self.publish(Topic.STATS, **payload)

    def add_round(self):
        with self._lock:
            self.rounds += 1

    def switch_project(self, project_id: str):
        with self._lock:
            self.current_project_id = project_id
        self.publish(Topic.PROJECT, project_id=project_id)

    def elapsed(self) -> float:
        with self._lock:
            if self.started_at is None:
                return 0.0
            return time.time() - self.started_at


# 全局单例：与旧版 run_cache 同角色，但只承载状态，不放业务对象
state = AppState()
