"""SCRIPT_FRAMEWORK 入口。

用法：  python app.py   （工作目录任意，内部已固定为脚本所在目录）
热键：  F8 启动/暂停    F12 停止（不退出应用）
"""
import os
import sys

# 相对路径基准 = SCRIPT_FRAMEWORK
os.chdir(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.getcwd())

from PySide6.QtWidgets import QApplication, QMessageBox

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


def install_hotkeys(ctx):
    """全局热键（keyboard 库，任意焦点下可用）。"""
    import keyboard

    hk_start = str(ctx.config.get("hotkey_start_stop", "f8")).lower()
    hk_stop = str(ctx.config.get("hotkey_stop", "f12")).lower()

    def on_key(event):
        name = (event.name or "").lower()
        if event.event_type != "down":
            return
        try:
            if name == hk_start:
                if state.running:
                    ctx.runner.stop(source="hotkey")
                else:
                    project = ctx.current_project()
                    if project is not None:
                        ctx.runner.start(project)
            elif name == hk_stop:
                ctx.runner.stop(source="hotkey")
        except Exception as e:  # 热键线程里的异常只能进日志
            ctx.logger.error(f"热键处理出错（{name}）：{e}")

    keyboard.hook(on_key, suppress=False)


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(QSS)
    app.setApplicationName("SCRIPT_FRAMEWORK")

    # 单实例
    from PySide6.QtCore import QLockFile
    lock = QLockFile(os.path.join(os.environ.get("TEMP", "."), "script_framework.lock"))
    if not lock.tryLock(100):
        QMessageBox.critical(None, "SCRIPT_FRAMEWORK",
                             "应用已在运行（检查系统托盘）。")
        sys.exit(1)

    logger = Logger(state, "log")
    config = AppConfig("config.json")
    projects = ProjectManager("projects")
    runner = Runner(state, logger)
    scheduler = Scheduler(state, runner, projects, logger, config, "tasks.json")
    bus = UiBus(state)
    ctx = AppCtx(state, logger, config, projects, runner, scheduler, bus)

    # 启动时同步一次当前项目
    cur = ctx.current_project()
    if cur:
        state.switch_project(cur.id)
        logger.info(f"当前项目：{cur.name}（{cur.id}）")
    logger.info("SCRIPT_FRAMEWORK 已启动 · F8 启动/暂停 · F12 停止")

    window = MainWindow(ctx)
    window.show()

    try:
        install_hotkeys(ctx)
    except Exception as e:  # keyboard 权限等
        logger.warn(f"全局热键不可用：{e}")

    app.aboutToQuit.connect(lambda: (scheduler.shutdown(), runner.stop(source="exit")))
    code = app.exec()
    sys.exit(code)


if __name__ == "__main__":
    main()
