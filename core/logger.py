"""日志系统：写文件 + 通过 AppState 广播给 UI。

文本日志: log/YYYY.MM.DD.txt
截图日志: log/YYYY.MM.DD_PicLogger/HH.MM.SS_mmm.jpg   （与旧版目录命名保持一致，
         箱子识别工具按 *_PicLogger 目录扫描）
"""
import os
import threading
import time
from datetime import datetime

import cv2

from .state import AppState, Topic


class Logger:
    LEVEL_FILE = {"info": "INFO ", "success": "OK   ", "warn": "WARN ", "error": "ERR  ", "debug": "DEBUG"}

    def __init__(self, app_state: AppState, log_root: str):
        self.state = app_state
        self.root = log_root
        os.makedirs(self.root, exist_ok=True)
        os.makedirs(os.path.join(self.root, ".trash"), exist_ok=True)
        self._flock = threading.Lock()
        self._scn_lock = threading.Lock()

    # ---------- 文本日志 ----------
    def log(self, level: str, msg: str):
        now = datetime.now()
        line = f"{now.strftime('%H:%M:%S')} [{self.LEVEL_FILE.get(level, 'INFO ')}] {msg}"
        fname = os.path.join(self.root, now.strftime("%Y.%m.%d") + ".txt")
        try:
            with self._flock:
                with open(fname, "a", encoding="utf-8") as f:
                    f.write(line + "\n")
        except OSError:
            pass
        self.state.publish(Topic.LOG, level=level, msg=msg, ts=now.strftime("%H:%M:%S"))

    def info(self, msg): self.log("info", msg)
    def success(self, msg): self.log("success", msg)
    def warn(self, msg): self.log("warn", msg)
    def error(self, msg): self.log("error", msg)
    def debug(self, msg): self.log("debug", msg)

    # ---------- 截图日志 ----------
    def log_scn(self, frame_bgr, reason: str = "") -> str | None:
        """把一帧 BGR 截图存入当日 PicLogger 目录，返回文件路径。"""
        if frame_bgr is None:
            return None
        now = datetime.now()
        folder = os.path.join(self.root, now.strftime("%Y.%m.%d") + "_PicLogger")
        try:
            os.makedirs(folder, exist_ok=True)
            name = now.strftime("%H.%M.%S") + f"_{int(now.microsecond / 1000):03d}.jpg"
            path = os.path.join(folder, name)
            with self._scn_lock:
                cv2.imencode(".jpg", frame_bgr, [cv2.IMWRITE_JPEG_QUALITY, 92])[1].tofile(path)
            self.info(f"截图已保存 {name} {reason}")
            return path
        except OSError as e:
            self.warn(f"截图保存失败: {e}")
            return None

    def trash_file(self, path: str) -> bool:
        """把文件移入 log/.trash/（用于素材替换前备份）。"""
        try:
            dst = os.path.join(self.root, ".trash",
                               f"{int(time.time() * 1000)}_" + os.path.basename(path))
            os.replace(path, dst)
            return True
        except OSError:
            return False
