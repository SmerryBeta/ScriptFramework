"""鼠键输入封装：pyautogui / pynput / user32.mouse_event 三件套。

保持与旧版实际行为一致：
- 坐标点击、按键 → pyautogui
- 按下/释放（录制回放） → pynput Controller（先 moveTo）
- 防挂机连点 → user32.mouse_event 原始事件
"""
import ctypes
import random
import threading

import pyautogui

user32 = ctypes.windll.user32

# 旧版震荡指数：让延迟/坐标带一点随机抖动
OSCILLATION_INDEX = 0.2


def make_oscillation(number: float) -> float:
    return random.random() * OSCILLATION_INDEX * number + number


def beep_async(freq: int, duration: int):
    """winsound 响铃（线程内执行，不阻塞引擎）。"""
    def _run():
        try:
            import winsound
            winsound.Beep(freq, duration)
        except Exception:
            pass

    threading.Thread(target=_run, daemon=True).start()


class InputCtl:
    # ---------- 高层操作 ----------
    @staticmethod
    def click(x: int, y: int, btn: str = "left"):
        pyautogui.click(x, y, button=btn)

    @staticmethod
    def press(key: str):
        pyautogui.press(key)

    @staticmethod
    def move(x: int, y: int, duration: float = 0.03):
        pyautogui.moveTo(x, y, duration=duration)

    # ---------- 按下/释放（供 $l_p/$l_r/$r_p/$r_r 原子操作） ----------
    @staticmethod
    def press_button(btn: str, x: int, y: int):
        from pynput.mouse import Controller, Button
        mc = Controller()
        pyautogui.moveTo(x, y, duration=0.03)
        mc.press(Button.left if btn == "left" else Button.right)

    @staticmethod
    def release_button(btn: str, x: int, y: int):
        from pynput.mouse import Controller, Button
        mc = Controller()
        pyautogui.moveTo(x, y, duration=0.03)
        mc.release(Button.left if btn == "left" else Button.right)

    @staticmethod
    def scroll(dy: int):
        from pynput.mouse import Controller
        Controller().scroll(0, dy)

    # ---------- 键盘 ----------
    @staticmethod
    def write(text: str):
        import keyboard
        keyboard.write(text)

    @staticmethod
    def key_down(key: str):
        import keyboard
        keyboard.press(key.lower())

    @staticmethod
    def key_up(key: str):
        import keyboard
        keyboard.release(key.lower())  # 修正旧版 $k_r 误用 press 的缺陷

    # ---------- 原始点击（防挂机线程用） ----------
    @staticmethod
    def raw_left_click(press_gap: float = 0.1):
        user32.mouse_event(0x0002, 0, 0, 0, 0)
        _sleep(press_gap)
        user32.mouse_event(0x0004, 0, 0, 0, 0)


def _sleep(sec: float):
    import time
    time.sleep(sec)
