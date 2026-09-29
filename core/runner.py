"""脚本运行器：管理主事件线程 + 防挂机点击线程。

start(project) → 载入素材缓存 → 循环执行 main 事件（每轮重读 txt，支持热更新）
stop() 置 running=False 并等待线程退出。
"""
import threading
import time

from .event import Event, EngineContext
from .input_ctl import InputCtl, beep_async, make_oscillation
from .matcher import Matcher
from .pic_cache import PicCache
from .state import AppState


class Runner:
    def __init__(self, state: AppState, logger):
        self.state = state
        self.logger = logger
        self.ctx: EngineContext | None = None
        self._threads: list[threading.Thread] = []
        self._hotkey_beep = True

    # ---------- 生命周期 ----------
    @property
    def running(self) -> bool:
        return self.state.running

    def start(self, project) -> bool:
        if self.state.running:
            self.logger.warn("脚本已在运行中")
            return False
        if not main_path(project).exists():
            self.logger.error(f"main 脚本不存在：{project.main_event_rel()}")
            return False

        cache = PicCache()
        try:
            n = cache.load(str(project.image_dir))
        except Exception as e:
            self.logger.error(f"素材图加载失败，启动中止：{e}")
            return False
        self.logger.info(f"已载入素材图 {n} 张（{project.image_dir}）")
        if n == 0:
            self.logger.warn("素材目录为空，脚本将无事可做")

        self.ctx = EngineContext(
            state=self.state,
            logger=self.logger,
            cache=cache,
            matcher=Matcher(float(project.data.get("match_threshold", 0.006))),
            project=project,
        )
        self.state.set_running(True, source="runner")

        t1 = threading.Thread(target=self._main_loop, name="engine-main", daemon=True)
        self._threads = [t1]
        t1.start()
        interval = float(project.data.get("anti_afk_interval", 0))
        if interval > 0:
            t2 = threading.Thread(target=self._anti_afk_loop, args=(interval,),
                                  name="engine-anticlick", daemon=True)
            self._threads.append(t2)
            t2.start()
        self.logger.success(f"脚本已启动 | 项目 {project.name} | main: {project.main_event_rel()}")
        return True

    def stop(self, source: str = "ui"):
        if not self.state.running:
            return
        self.state.set_running(False, source=source)
        for t in self._threads:
            t.join(timeout=5)
        self._threads.clear()
        self.logger.info(f"脚本已停止（{source}）")

    # ---------- 主循环 ----------
    def _main_loop(self):
        ctx = self.ctx
        while self.state.running:
            try:
                # 每轮重建 Event = 重新读取 main.txt，编辑器保存后下一轮即生效
                main = Event(ctx, "main", event_path=str(main_path(ctx.project)), is_main=True)
                main.execute(skip=True)
                self.state.add_round()
            except Exception as e:
                self.logger.error(f"主循环异常（下一轮重试）：{e}")
                time.sleep(1)

    # ---------- 防挂机点击 ----------
    def _anti_afk_loop(self, interval: float):
        state = self.state
        self.logger.info(f"防挂机点击线程已启动，间隔约 {interval:.0f}s")
        notified = False
        while state.running:
            target = make_oscillation(interval)
            waited = 0.0
            while waited < target and state.running:
                time.sleep(0.1)
                waited += 0.1
            if not state.running:
                break
            if state.mutex:
                if not notified:
                    notified = True
                    self.logger.info("防挂机线程暂停：主事件正在精确操作")
                continue
            notified = False
            try:
                import pyautogui
                pyautogui.moveTo(make_oscillation(960), make_oscillation(540), duration=0.05)
                pyautogui.moveTo(11, 11, duration=0.05)
            except Exception:
                pass  # FailSafeException（鼠标甩到角落）等，忽略本轮
            InputCtl.raw_left_click(make_oscillation(0.1))
            # 与旧版一致：防挂机点击后响铃提示（受项目 beep 开关控制）
            if self.ctx.project.data.get("beep", True):
                beep_async(555, 666)
            self.logger.info("防挂机：已点击一次")


def main_path(project):
    """main 脚本绝对路径（project.json 里的 main 为项目内相对路径）。"""
    from pathlib import Path
    return Path(project.root) / project.main_event_rel()
