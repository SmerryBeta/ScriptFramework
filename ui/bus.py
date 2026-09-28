"""引擎线程 → UI 线程 的安全桥接。

core 的 publish 回调发生在引擎线程，这里先入队，由主线程 QTimer 每帧搬出
并转发为 Qt 信号，保证所有 UI 更新都在主线程。
"""
from collections import deque

from PySide6.QtCore import QObject, QTimer, Signal

from core.state import Topic


class UiBus(QObject):
    sig_log = Signal(str, str, str)      # level, msg, ts
    sig_running = Signal(bool)
    sig_status = Signal(dict)            # event/line/click_count/rounds
    sig_sched = Signal(str, str)         # task_id, phase

    def __init__(self, state, parent=None):
        super().__init__(parent)
        self._queue = deque(maxlen=5000)
        state.subscribe(self._collect)
        self._timer = QTimer(self)
        self._timer.setInterval(80)
        self._timer.timeout.connect(self._drain)
        self._timer.start()

    def _collect(self, topic: str, payload: dict):
        self._queue.append((topic, dict(payload)))

    def _drain(self):
        while self._queue:
            topic, payload = self._queue.popleft()
            if topic == Topic.LOG:
                self.sig_log.emit(payload.get("level", "info"),
                                  payload.get("msg", ""),
                                  payload.get("ts", ""))
            elif topic == Topic.RUNNING:
                self.sig_running.emit(bool(payload.get("running")))
            elif topic in (Topic.STATUS, Topic.STATS):
                self.sig_status.emit(payload)
            elif topic == Topic.SCHED:
                self.sig_sched.emit(payload.get("task_id", ""), payload.get("phase", ""))
