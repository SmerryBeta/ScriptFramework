"""动作注册表：定时任务里的每一步都是一个 Action。

新增动作 = 用 @register 装饰一个 execute(ctx, params) 函数，UI 的参数表单
会根据 params 自动生成，无需改界面代码。

内置动作：
  shell         执行 bat / 任意命令行（隐藏窗口、超时、失败策略、输出进日志）
  restart_game  杀游戏/Steam 后重新启动（Python 实现，不走 bat，避免挂死）
  launch_game   仅启动游戏（不杀进程）
  start_script  启动某项目的自动化
  stop_script   停止自动化
  focus_window  按标题模糊查找窗口并置顶
  lock_desktop  锁屏（LockWorkStation）
  unlock_desktop 输密码解锁（配合 AHK 假锁屏，同旧版 Timer）
  wait_until    等到指定 HH:MM
  wait_sec      等待 N 秒
  click_until   超时内循环匹配并点击图片（如 retry.png）
"""
import ctypes
import os
import subprocess
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Callable, Dict, List

import pyautogui


# ---------- 参数描述（供 UI 自动生成表单） ----------
@dataclass
class ParamSpec:
    key: str
    label: str
    type: str = "str"           # str | int | float | bool | choice | path | password | project
    default: Any = ""
    choices: list = field(default_factory=list)   # choice 时的可选值 [(value,label),...]
    hint: str = ""


@dataclass
class ActionSpec:
    id: str
    label: str
    params: List[ParamSpec]
    func: Callable
    desc: str = ""


REGISTRY: Dict[str, ActionSpec] = {}


def register(action_id: str, label: str, params: List[ParamSpec] = None, desc: str = ""):
    def deco(func):
        REGISTRY[action_id] = ActionSpec(action_id, label, params or [], func, desc)
        return func
    return deco


class ActionContext:
    """动作执行时能拿到的东西（由调度器组装）。"""

    def __init__(self, app_state, runner, project_manager, logger, app_config,
                 cancel=None):
        import threading
        self.state = app_state
        self.runner = runner
        self.projects = project_manager
        self.logger = logger
        self.config = app_config
        self.cancel = cancel or threading.Event()   # 任务被取消时置位


class AbortTask(Exception):
    """动作失败且策略为 abort 时抛出，终止后续动作。"""


# ---------- 内置动作 ----------
@register("shell", "执行命令 / bat 脚本", [
    ParamSpec("command", "命令或脚本路径", "path", hint="如 scripts\\restart_game.bat 或任意命令行"),
    ParamSpec("args", "参数（可选）", "str", ""),
    ParamSpec("workdir", "工作目录（可选）", "path", ""),
    ParamSpec("hidden", "隐藏窗口运行", "bool", True),
    ParamSpec("timeout_sec", "超时秒数（0=不限）", "int", 600),
    ParamSpec("on_fail", "失败时", "choice", "continue", choices=[("continue", "继续后续动作"), ("abort", "中止任务")]),
], desc="执行任意命令行或 bat/cmd 脚本，输出会写进日志；可隐藏黑框、设超时")
def action_shell(ctx: ActionContext, p: Dict[str, Any]):
    cmd = str(p.get("command", "")).strip()
    if not cmd:
        raise ValueError("shell 动作缺少 command")
    if p.get("args"):
        cmd = f'{cmd} {p["args"]}'
    workdir = str(p.get("workdir", "")).strip() or None
    hidden = bool(p.get("hidden", True))
    timeout = int(p.get("timeout_sec", 600) or 0)

    flags = subprocess.CREATE_NO_WINDOW if hidden else 0
    ctx.logger.info(f"[shell] {cmd}")
    try:
        # stdin=DEVNULL：Windows 下 bat 里的 `timeout` 在管道 stdin 上会永久挂死
        # 注意：含 `start` 拉起 GUI（如 Steam）的 bat 仍可能挂住，游戏启停请用 restart_game
        completed = subprocess.run(
            cmd, shell=True, cwd=workdir, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout or None,
            creationflags=flags, stdin=subprocess.DEVNULL,
        )
        out = (completed.stdout or "").strip()
        err = (completed.stderr or "").strip()
        if out:
            for ln in out.splitlines()[:40]:
                ctx.logger.info(f"[shell] {ln}")
        if completed.returncode != 0:
            msg = f"[shell] 退出码 {completed.returncode}" + (f"：{err[:300]}" if err else "")
            ctx.logger.warn(msg)
            if p.get("on_fail") == "abort":
                raise AbortTask(msg)
        elif err:
            for ln in err.splitlines()[:10]:
                ctx.logger.warn(f"[shell] {ln}")
    except subprocess.TimeoutExpired:
        msg = f"[shell] 超时（{timeout}s）已放弃：{cmd}"
        ctx.logger.error(msg)
        if p.get("on_fail") == "abort":
            raise AbortTask(msg)


def _project_env(ctx: ActionContext, key: str, default: str = "") -> str:
    pid = ctx.state.current_project_id
    proj = ctx.projects.get(pid) if pid else None
    if proj is None:
        return default
    return str(proj.env(key) or default).strip() or default


def _sleep_cancellable(ctx: ActionContext, sec: float):
    end = time.time() + sec
    while time.time() < end:
        if ctx.cancel.is_set():
            raise AbortTask("已取消")
        time.sleep(min(0.5, max(0.05, end - time.time())))


def _kill_process(ctx: ActionContext, image_name: str):
    flags = subprocess.CREATE_NO_WINDOW
    r = subprocess.run(
        ["taskkill", "/F", "/IM", image_name],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        stdin=subprocess.DEVNULL, creationflags=flags,
    )
    # 128 = 进程不存在，视为成功
    if r.returncode not in (0, 128):
        err = (r.stderr or r.stdout or "").strip()
        ctx.logger.warn(f"[game] taskkill {image_name} 退出码 {r.returncode}"
                        + (f"：{err[:200]}" if err else ""))
    else:
        ctx.logger.info(f"[game] 已结束（或不存在）：{image_name}")


# 与旧 Timer.start_pa 一致
REGION_CN = "cn-northwest-1"
REGION_ASIA = "ap-northeast-1"
REGION_CHOICES = [
    (REGION_CN, "国服 cn-northwest-1"),
    (REGION_ASIA, "亚服 ap-northeast-1"),
]
_REGION_ALIASES = {
    "": REGION_CN,
    "cn": REGION_CN,
    "国服": REGION_CN,
    "china": REGION_CN,
    REGION_CN: REGION_CN,
    "asia": REGION_ASIA,
    "亚服": REGION_ASIA,
    "jp": REGION_ASIA,
    REGION_ASIA: REGION_ASIA,
}


def _default_region(ctx: ActionContext) -> str:
    pid = ctx.state.current_project_id
    proj = ctx.projects.get(pid) if pid else None
    if proj is not None:
        regs = proj.data.get("env", {}).get("regions") or []
        if isinstance(regs, list) and regs:
            return str(regs[0])
    return REGION_CN


def _resolve_region(ctx: ActionContext, region: str) -> str:
    raw = str(region or "").strip()
    if not raw:
        return _default_region(ctx)
    key = raw.lower() if raw.isascii() else raw
    if key in _REGION_ALIASES:
        return _REGION_ALIASES[key]
    # 已是完整 region id
    if "-" in raw:
        return raw
    return _default_region(ctx)


def _launch_steam_game(ctx: ActionContext, region: str):
    steam = _project_env(
        ctx, "steam_path", r"C:\Program Files (x86)\Steam\steam.exe")
    game_id = _project_env(ctx, "game_id", "1260320")
    if not os.path.isfile(steam):
        raise FileNotFoundError(f"Steam 不存在：{steam}（设置页→项目 env.steam_path）")
    region = _resolve_region(ctx, region)
    cmd = [steam, "-applaunch", str(game_id), "-region", region]
    # 与旧 Timer 一致：新控制台拉起 Steam GUI。
    # 切勿 CREATE_NO_WINDOW —— 隐藏子系统下 Steam/-applaunch 经常不起游戏窗口。
    subprocess.Popen(cmd, creationflags=subprocess.CREATE_NEW_CONSOLE)
    ctx.logger.info(f"[game] 已启动 Steam -applaunch {game_id} region={region}")


def _wait_game_window(ctx: ActionContext, timeout_sec: float) -> bool:
    title = _project_env(ctx, "window_title", "猛兽派对")
    aliases = [t for t in (title, "猛兽派对", "Party Animals") if t]
    if timeout_sec <= 0:
        return False
    ctx.logger.info(f"[game] 等待窗口出现（{timeout_sec:.0f}s）：{aliases[0]}")
    end = time.time() + timeout_sec
    while time.time() < end:
        if ctx.cancel.is_set():
            raise AbortTask("已取消")
        for t in aliases:
            if _find_window(t):
                ctx.logger.info(f"[game] 已检测到窗口：{t}")
                return True
        time.sleep(1)
    ctx.logger.warn(f"[game] {timeout_sec:.0f}s 内未出现游戏窗口，继续后续动作")
    return False


@register("restart_game", "重启游戏（杀进程后启动）", [
    ParamSpec("region", "区服", "choice", REGION_CN, choices=REGION_CHOICES,
              hint="与旧 Timer 一致：国服 cn-northwest-1 / 亚服 ap-northeast-1"),
    ParamSpec("kill_wait_sec", "杀进程后等待秒", "float", 5),
    ParamSpec("wait_window_sec", "等待游戏窗口秒（0=不等）", "float", 90),
], desc="等同旧 Timer：taskkill → 等待 → Steam -applaunch -region（必须选区服）")
def action_restart_game(ctx: ActionContext, p: Dict[str, Any]):
    region = _resolve_region(ctx, p.get("region", ""))
    wait = float(p.get("kill_wait_sec", 5) or 5)
    wait_win = float(p.get("wait_window_sec", 90) or 0)
    label = "亚服" if region == REGION_ASIA else "国服" if region == REGION_CN else region
    ctx.logger.info(f"[game] 重启（{label} / {region}）：结束 PartyAnimals / Steam …")
    _kill_process(ctx, "PartyAnimals.exe")
    _sleep_cancellable(ctx, min(3.0, wait))
    _kill_process(ctx, "steam.exe")
    _sleep_cancellable(ctx, wait)
    _launch_steam_game(ctx, region)
    _wait_game_window(ctx, wait_win)


@register("launch_game", "启动游戏（不杀进程）", [
    ParamSpec("region", "区服", "choice", REGION_CN, choices=REGION_CHOICES,
              hint="与旧 Timer 一致：国服 / 亚服"),
    ParamSpec("wait_window_sec", "等待游戏窗口秒（0=不等）", "float", 90),
], desc="仅 Steam -applaunch -region（新控制台），不结束现有进程")
def action_launch_game(ctx: ActionContext, p: Dict[str, Any]):
    region = _resolve_region(ctx, p.get("region", ""))
    wait_win = float(p.get("wait_window_sec", 90) or 0)
    label = "亚服" if region == REGION_ASIA else "国服" if region == REGION_CN else region
    ctx.logger.info(f"[game] 启动（{label} / {region}）")
    _launch_steam_game(ctx, region)
    _wait_game_window(ctx, wait_win)


@register("start_script", "启动自动化脚本", [
    ParamSpec("project", "项目", "project", hint="留空 = 当前项目"),
], desc="启动指定项目的图像识别自动化（等同按 F8）")
def action_start_script(ctx: ActionContext, p: Dict[str, Any]):
    pid = p.get("project") or ctx.state.current_project_id
    if not pid:
        raise ValueError("未指定项目")
    project = ctx.projects.get(pid)
    if project is None:
        raise ValueError(f"项目不存在：{pid}")
    if ctx.state.running:
        ctx.logger.warn("[start_script] 脚本已在运行，先停止再启动")
        ctx.runner.stop(source="scheduler")
        time.sleep(1)
    ctx.runner.start(project)


@register("stop_script", "停止自动化脚本", [], desc="停止正在运行的自动化（等同按 F12）")
def action_stop_script(ctx: ActionContext, p: Dict[str, Any]):
    ctx.runner.stop(source="scheduler")


@register("focus_window", "窗口置顶", [
    ParamSpec("title", "窗口标题（模糊匹配）", "str", "", hint="留空 = 用当前项目 env.window_title"),
], desc="按标题模糊找到窗口并置顶到前台（如把游戏窗口提到最前）")
def action_focus_window(ctx: ActionContext, p: Dict[str, Any]):
    import win32con
    import win32gui

    title = str(p.get("title", "")).strip()
    if not title:
        pid = ctx.state.current_project_id
        title = ctx.projects.get(pid).env("window_title") if pid else ""
    if not title:
        raise ValueError("focus_window 缺少标题")

    hwnd = _find_window(title)
    if not hwnd and title != "Party Animals":
        hwnd = _find_window("Party Animals")
    if not hwnd:
        ctx.logger.warn(f"[focus_window] 未找到窗口：{title}")
        return
    win32gui.SetWindowPos(hwnd, win32con.HWND_TOPMOST, 0, 0, 0, 0,
                          win32con.SWP_NOMOVE | win32con.SWP_NOSIZE)
    try:
        win32gui.SetForegroundWindow(hwnd)
    except Exception:
        pass  # 系统常拒绝抢焦点，置顶仍有效
    ctx.logger.info(f"[focus_window] 已置顶：{title}")


def _find_window(title_part: str):
    import win32gui
    found = []

    def cb(hwnd, _):
        if win32gui.IsWindowVisible(hwnd):
            text = win32gui.GetWindowText(hwnd)
            if text and title_part in text:
                found.append(hwnd)
    win32gui.EnumWindows(cb, None)
    return found[0] if found else None


def _lock_password(ctx: ActionContext) -> str:
    """取当前项目的锁屏密码（设置页 → 当前项目 → 锁屏密码）。"""
    pid = ctx.state.current_project_id
    proj = ctx.projects.get(pid) if pid else None
    return (proj.env("lock_password") if proj else "").strip()


@register("lock_desktop", "锁定电脑", [],
          desc="调用 Windows 锁屏（挂机收工时用）；未设置密码时自动跳过")
def action_lock_desktop(ctx: ActionContext, p: Dict[str, Any]):
    if not _lock_password(ctx):
        ctx.logger.info("[lock] 未设置锁屏密码，跳过锁屏（可在 设置页→当前项目→锁屏密码 配置）")
        return
    ctx.logger.info("[lock] LockWorkStation")
    ctypes.windll.user32.LockWorkStation()


@register("unlock_desktop", "输入密码解锁（配合 AHK 假锁屏）", [
    ParamSpec("password", "锁屏密码", "password", "", hint="留空 = 用当前项目 env.lock_password"),
], desc="向假锁屏输入密码解锁电脑；未设置密码时自动跳过（视为电脑本就未锁）")
def action_unlock_desktop(ctx: ActionContext, p: Dict[str, Any]):
    import keyboard
    pwd = str(p.get("password", "")).strip() or _lock_password(ctx)
    if not pwd:
        ctx.logger.info("[unlock] 未设置锁屏密码，跳过解锁（视为电脑未被锁定）")
        return
    ctx.logger.info("[unlock] 尝试解锁…")
    time.sleep(1)
    for _ in range(3):
        pyautogui.press("esc")
        time.sleep(0.3)
    keyboard.write(pwd)
    time.sleep(0.3)
    pyautogui.press("enter")
    time.sleep(2)


@register("wait_until", "等待到指定时刻", [
    ParamSpec("time", "时刻", "time", "02:30"),
    ParamSpec("end_when_script_stops", "脚本停止则提前结束", "bool", True,
              hint="挂机任务用：quit_desktop/F8 停脚本后不再一直显示「执行中」"),
], desc="阻塞到指定时刻；默认若自动化脚本已启动又停止则提前结束（避免卡到 02:30）")
def action_wait_until(ctx: ActionContext, p: Dict[str, Any]):
    target = str(p.get("time", "00:00")).strip()
    hh, mm = target.split(":")
    now = datetime.now()
    tgt = now.replace(hour=int(hh) % 24, minute=int(mm) % 60, second=0, microsecond=0)
    if tgt <= now:
        tgt += timedelta(days=1)
    end_on_stop = bool(p.get("end_when_script_stops", True))
    saw_running = bool(ctx.state.running)
    tip = f"等待到 {tgt:%H:%M}"
    if end_on_stop:
        tip += "（脚本停止可提前结束）"
    ctx.logger.info(f"[wait_until] {tip}")
    while datetime.now() < tgt:
        if ctx.cancel.is_set():
            ctx.logger.warn("[wait_until] 已取消")
            return
        if end_on_stop:
            if ctx.state.running:
                saw_running = True
            elif saw_running:
                ctx.logger.info("[wait_until] 脚本已停止，提前结束等待")
                return
        time.sleep(0.5)
    ctx.logger.info(f"[wait_until] 到点 {target}")


@register("wait_sec", "等待 N 秒", [
    ParamSpec("seconds", "秒数", "float", 10),
], desc="暂停若干秒再继续下一个动作（如等游戏启动完）")
def action_wait_sec(ctx: ActionContext, p: Dict[str, Any]):
    sec = float(p.get("seconds", 0))
    ctx.logger.info(f"[wait] {sec}s")
    end = time.time() + sec
    while time.time() < end:
        if ctx.cancel.is_set():
            return
        time.sleep(min(1, max(0.05, end - time.time())))


@register("click_until", "循环匹配点击图片", [
    ParamSpec("image", "图片路径", "path", "retry.png",
              hint="相对当前项目 target_image/，或绝对路径"),
    ParamSpec("timeout_sec", "超时秒数", "float", 120),
    ParamSpec("interval_sec", "轮询间隔秒", "float", 0.1),
], desc="在超时内反复截屏匹配并点击（等同旧 Timer 点 retry.png）")
def action_click_until(ctx: ActionContext, p: Dict[str, Any]):
    import cv2
    from core.matcher import Matcher

    image = str(p.get("image", "")).strip()
    if not image:
        raise ValueError("click_until 缺少 image")
    timeout = float(p.get("timeout_sec", 120) or 120)
    interval = float(p.get("interval_sec", 0.1) or 0.1)

    path = image
    if not os.path.isabs(path):
        pid = ctx.state.current_project_id
        proj = ctx.projects.get(pid) if pid else None
        if proj is not None:
            candidate = os.path.join(str(proj.image_dir), image)
            if os.path.isfile(candidate):
                path = candidate
            else:
                # 也允许写 target_image/xxx.png 这种带前缀的相对路径
                candidate2 = os.path.join(str(proj.root), image)
                if os.path.isfile(candidate2):
                    path = candidate2
        if not os.path.isabs(path) and not os.path.isfile(path):
            path = os.path.abspath(path)

    tmpl = cv2.imread(path)
    if tmpl is None:
        raise FileNotFoundError(f"click_until 无法加载图片：{path}")

    thr = 0.006
    if ctx.state.current_project_id:
        proj = ctx.projects.get(ctx.state.current_project_id)
        if proj is not None:
            thr = float(proj.data.get("match_threshold", 0.006))
    matcher = Matcher(thr)
    clicks = 0
    end = time.time() + timeout
    ctx.logger.info(f"[click_until] {os.path.basename(path)} 最多 {timeout:.0f}s")
    while time.time() < end:
        if ctx.cancel.is_set():
            ctx.logger.warn("[click_until] 已取消")
            return
        screen = matcher.grab_screen()
        xy = matcher.find(screen, tmpl)
        if xy is not None:
            pyautogui.click(xy[0], xy[1])
            clicks += 1
            ctx.logger.info(f"[click_until] 点击 ({xy[0]},{xy[1]}) ×{clicks}")
        time.sleep(interval)
    ctx.logger.info(f"[click_until] 结束，共点击 {clicks} 次")
