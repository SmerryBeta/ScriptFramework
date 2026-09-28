"""event DSL 解释器（自 obj/Event.py 移植，语法完全兼容）。

行格式：
  # 注释
  $原子操作              如 $sleep-1.5  $l_p-100,200  $scroll-&1  $write-文本  $k_p-f  $k_r-f
  <键>-<图片路径>        如 Left-target_image/start.png   匹配到图后按键/点击
  <键>-<图片路径>-<秒>   超时秒数，超时跳过该行
  {事件名}-<图片路径>    匹配到图后递归执行 event/<事件名>.txt

与旧版的差异（均为修复而非改语法）：
  1. 单行异常不再中断整个线程，记录日志后跳过；
  2. $k_r 现在真正释放按键（旧版误写成 press）；
  3. $write-含-连字符-的文本 不再因超时解析崩溃；
  4. 缺失素材图的行会跳过并记录一次告警，而不是抛 FileNotFoundError。
"""
import os
import re
import threading
import time
from dataclasses import dataclass, field

from .input_ctl import InputCtl
from .state import AppState, Topic

MAX_DEPTH = 6          # 子事件递归深度上限
RETRY_INTERVAL = 0.15  # 等图期间的轮询间隔（旧版无间隔靠截图耗时）


@dataclass
class EngineContext:
    """一次运行会话共享的对象包，由 Runner 组装。"""
    state: AppState
    logger: object          # core.logger.Logger
    cache: object           # core.pic_cache.PicCache
    matcher: object         # core.matcher.Matcher
    project: object         # core.project.Project
    missing_reported: set = field(default_factory=set)


class Event:
    def __init__(self, ctx: EngineContext, event_name: str,
                 event_path: str | None = None, is_main: bool = False, depth: int = 0):
        self.ctx = ctx
        self.is_main = is_main
        self.depth = depth
        self.event_name = event_name
        p = ctx.project
        if event_path is None:
            event_path = str(p.event_path(event_name))
        self.event_path = event_path
        self.path_list = self._read_lines()

    # ---------- 脚本读取 ----------
    def _read_lines(self) -> list[str]:
        try:
            with open(self.event_path, encoding="utf-8") as f:
                return [ln.strip() for ln in f.readlines() if not ln.lstrip().startswith("#")]
        except OSError:
            self.ctx.logger.error(f"事件脚本不存在：{self.event_path}")
            return []

    # ---------- 执行 ----------
    def execute(self, skip: bool = False):
        ctx = self.ctx
        state = ctx.state
        state.set_status(event=self.event_name)
        delay = float(ctx.project.data.get("delay", 0))

        for raw_line in self.path_list:
            if not state.running:
                return
            if not raw_line:
                continue

            time.sleep(delay)
            line = raw_line.strip()
            state.set_status(line=line)

            try:
                # 原子操作优先解析，避免 $write-a-b 被误当带超时的图片行
                if line.startswith("$"):
                    self.script_operation(line)
                    continue

                sp = line.split("-")
                wait_time = None
                if len(sp) == 3:
                    try:
                        wait_time = float(sp[2])
                        line = f"{sp[0]}-{sp[1]}"
                    except ValueError:
                        wait_time = None  # 文件名含 '-' 等情况，当作无超时

                match = re.search(r"\{(.*?)}-", line)
                pic_name = os.path.basename(line)
                target_image = ctx.cache.get(pic_name)

                if target_image is None:
                    if pic_name not in ctx.missing_reported:
                        ctx.missing_reported.add(pic_name)
                        ctx.logger.error(f"素材图缺失，跳过相关行：{pic_name} "
                                         f"（{self.event_path}）")
                    continue

                this_xy = self.find_on_screen(target_image)
                if skip and this_xy is None:
                    continue

                # 阻塞等图（带可选超时）
                start = time.time()
                warned = False
                while this_xy is None:
                    if not state.running:
                        return
                    if wait_time is not None and time.time() - start > wait_time:
                        ctx.logger.info(f"超时跳过：{line}")
                        break
                    if time.time() - start > float(ctx.project.data.get("line_timeout_warn", 60)) \
                            and not warned:
                        warned = True
                        ctx.logger.warn(f"等待超时（继续等待中）：{line} | 事件 {self.event_name}")
                    time.sleep(RETRY_INTERVAL)
                    this_xy = self.find_on_screen(target_image)
                if this_xy is None:
                    continue

                # 命中奖励前缀 → 截图记录
                for prefix in ctx.project.data.get("screenshot_prefixes", []):
                    if pic_name.startswith(prefix):
                        ctx.logger.log_scn(ctx.matcher.grab_screen(),
                                           reason=f"事件 {self.event_name} 命中 {pic_name}")
                        break

                if match:  # 子事件
                    sub_name = match.group(1)
                    sub_path = str(ctx.project.event_path(sub_name))
                    ctx.logger.info(f"触发子事件：{sub_name}（来自 {self.event_name}）")
                    if self.depth >= MAX_DEPTH:
                        ctx.logger.error(f"子事件嵌套超过 {MAX_DEPTH} 层，中止：{sub_name}")
                        continue
                    sub = Event(ctx, sub_name, event_path=sub_path,
                                is_main=False, depth=self.depth + 1)
                    if self.is_main:
                        state.set_mutex(True)   # 防挂机线程让路
                    try:
                        sub.execute()
                    finally:
                        if self.is_main:
                            state.set_mutex(False)
                else:  # 按键/点击
                    parts = line.split("-")
                    btn = parts[0].lower()
                    if btn in ("left", "right"):
                        InputCtl.click(this_xy[0], this_xy[1], btn)
                    else:
                        InputCtl.press(btn)
                    state.add_click()
                    if ctx.project.data.get("beep", True):
                        _beep_async(800, 500)
                    label = {"left": "左键", "right": "右键", "space": "空格"}.get(btn, f"按下{btn}")
                    ctx.logger.success(f"{label}：{os.path.splitext(pic_name)[0]}")
            except Exception as e:  # 单行失败不拖垮整晚
                ctx.logger.error(f"执行出错跳过行 [{line}]：{e}")

    # ---------- 原子操作 ----------
    def script_operation(self, line: str):
        ctx = self.ctx
        if line.startswith("$sleep"):
            _, duration = line.split("-", 1)
            time.sleep(float(duration))
        elif line.startswith("$print"):
            ctx.logger.info(line[7:].strip())
        elif line.startswith("$l_p"):
            x, y = _coords(line)
            InputCtl.press_button("left", x, y)
        elif line.startswith("$l_r"):
            x, y = _coords(line)
            InputCtl.release_button("left", x, y)
        elif line.startswith("$r_p"):
            x, y = _coords(line)
            InputCtl.press_button("right", x, y)
        elif line.startswith("$r_r"):
            x, y = _coords(line)
            InputCtl.release_button("right", x, y)
        elif line.startswith("$scroll"):
            _, num = line.split("-", 1)
            InputCtl.scroll(int(num.replace("&", "-")))
        elif line.startswith("$write"):
            idx = line.find("-")
            InputCtl.write(line[idx + 1:])
        elif line.startswith("$k_p"):
            _, btn = line.split("-", 1)
            InputCtl.key_down(btn)
        elif line.startswith("$k_r"):
            _, btn = line.split("-", 1)
            InputCtl.key_up(btn)
        else:
            raise ValueError(f"非法的原子语句 \"{line}\"")

    # ---------- 找图 ----------
    def find_on_screen(self, target_image):
        return self.ctx.matcher.find(self.ctx.matcher.grab_screen(), target_image)


def _coords(line: str) -> tuple[int, int]:
    _, crd = line.split("-", 1)
    x, y = crd.split(",")
    return int(x), int(y)


_beep_lock = threading.Lock()


def _beep_async(freq: int, duration: int):
    """winsound 响铃（线程内执行，不阻塞引擎）。"""
    def _run():
        try:
            import winsound
            winsound.Beep(freq, duration)
        except Exception:
            pass

    t = threading.Thread(target=_run, daemon=True)
    t.start()
