"""GUI 冒烟测试：离屏启动整个应用栈，2.5 秒后自动退出。

python tests/smoke_gui.py
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, ROOT)

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from core.appconfig import AppConfig
from core.logger import Logger
from core.project import ProjectManager
from core.runner import Runner
from core.state import state
from scheduler.scheduler import Scheduler
from ui.bus import UiBus
from ui.context import AppCtx
from ui.main_window import MainWindow
from ui.theme import QSS

app = QApplication([])
app.setStyle("Fusion")
app.setStyleSheet(QSS)

logger = Logger(state, "log")
config = AppConfig("config.json")
projects = ProjectManager("projects")
runner = Runner(state, logger)
scheduler = Scheduler(state, runner, projects, logger, config, "tasks.json")
bus = UiBus(state)
ctx = AppCtx(state, logger, config, projects, runner, scheduler, bus)
ctx.current_project() and state.switch_project(ctx.current_project().id)

win = MainWindow(ctx)
win.show()
print("[smoke] window built OK:", type(win).__name__)
print("[smoke] pages:", list(win.pages.keys()))
print("[smoke] projects:", [p.id for p in projects.list_projects()])

# 页面逐一切换，触发 on_show/渲染
def cycle_pages():
    for key in win.pages:
        win._nav(key)
    print("[smoke] all pages navigated OK")
    scheduler.shutdown()
    # Qt6 的 quit() 会先给窗口补发 close 事件；先置退出标志避免走“询问”弹窗
    QTimer.singleShot(300, quit_gracefully)

def quit_gracefully():
    win._quitting = True
    app.quit()

QTimer.singleShot(1200, cycle_pages)
rc = app.exec()
print("[smoke] event loop exited, rc =", rc)
sys.exit(rc)
