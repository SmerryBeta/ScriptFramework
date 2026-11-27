"""SCRIPT_FRAMEWORK 入口。

用法：  python app.py   （工作目录任意，内部已固定为脚本所在目录）
热键：  F8 启动/暂停    F12 停止（不退出应用）
"""
import os
import sys
import threading
import time

# 相对路径基准 = SCRIPT_FRAMEWORK
_FRAMEWORK_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.dirname(_FRAMEWORK_DIR)
os.chdir(_FRAMEWORK_DIR)
sys.path.insert(0, os.getcwd())
# 共用仓库根下 obj/signal_ipc.py（与旧 Timer / new_main 同一信号文件）
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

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


def _load_signal_ipc():
    """直接加载仓库根 obj/signal_ipc.py，避免 import obj 触发旧包初始化。"""
    import importlib.util
    path = os.path.join(_REPO_ROOT, "obj", "signal_ipc.py")
    spec = importlib.util.spec_from_file_location("ap_signal_ipc", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def install_start_signal_watcher(ctx):
    """轮询 obj/.start_signal；仅在未运行时启动当前项目（不 toggle）。"""
    ipc = _load_signal_ipc()
    stop = threading.Event()

    def loop():
        ctx.logger.info(f"文件启动信号监听已开启：{ipc.SIGNAL_PATH}")
        while not stop.is_set():
            try:
                if ipc.consume_start_signal():
                    if state.running:
                        ctx.logger.info("收到启动信号，但脚本已在运行，忽略")
                    else:
                        project = ctx.current_project()
                        if project is None:
                            ctx.logger.warn("收到启动信号，但无当前项目")
                        else:
                            ctx.logger.info("收到启动信号，正在启动脚本…")
                            ctx.runner.start(project)
            except Exception as e:
                ctx.logger.error(f"启动信号监听出错：{e}")
            time.sleep(0.3)

    t = threading.Thread(target=loop, name="start-signal", daemon=True)
    t.start()
    return stop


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

    signal_stop = install_start_signal_watcher(ctx)

    def _on_quit():
        signal_stop.set()
        scheduler.shutdown()
        runner.stop(source="exit")

    app.aboutToQuit.connect(_on_quit)
    code = app.exec()
    sys.exit(code)


if __name__ == "__main__":
    main()
