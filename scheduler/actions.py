"""动作注册表：定时任务里的每一步都是一个 Action。

新增动作 = 用 @register 装饰一个 execute(ctx, params) 函数，UI 的参数表单
会根据 params 自动生成，无需改界面代码。

内置动作：
  shell         执行 bat / 任意命令行（隐藏窗口、超时、失败策略、输出进日志）
  start_script  启动某项目的自动化
  stop_script   停止自动化
  focus_window  按标题模糊查找窗口并置顶
  lock_desktop  锁屏（LockWorkStation）
  unlock_desktop 输密码解锁（配合 AHK 假锁屏，同旧版 Timer）
  wait_until    等到指定 HH:MM
  wait_sec      等待 N 秒
"""
import ctypes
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
        completed = subprocess.run(
            cmd, shell=True, cwd=workdir, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout or None,
            creationflags=flags,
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


@register("start_script", "启动自动化脚本", [
    ParamSpec("project", "项目", "project", hint="留空 = 当前项目"),
], desc="启动指定项目的图像识别自动化（等同按 F8）")
def action_start_script(ctx: ActionContext, p: Dict[str, Any]):
    pid = p.get("project") or ctx.state.current_project_id
    if not pid:
        raise ValueError("未指定项目")
    project = ctx.projects.get(pid)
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
    if not hwnd:
        ctx.logger.warn(f"[focus_window] 未找到窗口：{title}")
        return
    win32gui.SetWindowPos(hwnd, win32con.HWND_TOPMOST, 0, 0, 0, 0,
                          win32con.SWP_NOMOVE | win32con.SWP_NOSIZE)
    win32gui.SetForegroundWindow(hwnd)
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
], desc="阻塞到当天的该时刻（已过则等明天），如 02:30 收工")
def action_wait_until(ctx: ActionContext, p: Dict[str, Any]):
    target = str(p.get("time", "00:00")).strip()
    hh, mm = target.split(":")
    now = datetime.now()
    tgt = now.replace(hour=int(hh) % 24, minute=int(mm) % 60, second=0, microsecond=0)
    if tgt <= now:
        tgt += timedelta(days=1)
    ctx.logger.info(f"[wait_until] 等待到 {tgt:%H:%M}")
    while datetime.now() < tgt:
        if ctx.cancel.is_set():
            ctx.logger.warn("[wait_until] 已取消")
            return
        time.sleep(1)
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
