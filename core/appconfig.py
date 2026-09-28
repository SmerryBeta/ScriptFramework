"""全局应用配置（SCRIPT_FRAMEWORK/config.json）。"""
import copy
import json
import os
import threading

APP_DEFAULTS = {
    "current_project": "",          # 启动时激活的项目 id
    "close_behavior": "ask",        # ask=有任务时询问 / tray=总是最小化到托盘 / exit=总是直接退出
    "hotkey_start_stop": "f8",      # 全局热键：启动/暂停
    "hotkey_stop": "f12",           # 全局热键：停止（不退出应用）
    "box_log_dir": "../log",        # 箱子识别默认扫描的日志目录
    "window_geometry": None,        # 窗口位置大小记忆
}


class AppConfig:
    def __init__(self, path: str):
        self.path = path
        self.data: dict = copy.deepcopy(APP_DEFAULTS)
        self._lock = threading.Lock()
        self.load()

    def load(self):
        if os.path.exists(self.path):
            try:
                with open(self.path, encoding="utf-8") as f:
                    user = json.load(f)
                self.data.update(user)
            except (OSError, json.JSONDecodeError):
                pass  # 配置损坏时退回默认值

    def get(self, key, default=None):
        return self.data.get(key, APP_DEFAULTS.get(key, default))

    def set(self, key, value, save=True):
        with self._lock:
            self.data[key] = value
            if save:
                try:
                    with open(self.path, "w", encoding="utf-8") as f:
                        json.dump(self.data, f, ensure_ascii=False, indent=2)
                except OSError:
                    pass
