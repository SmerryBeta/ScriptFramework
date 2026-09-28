"""屏幕截图 + 模板匹配。

沿用旧版算法：TM_SQDIFF_NORMED，min_val <= threshold 判定命中（阈值默认 0.006，
可在 project.json 调整）。score() 供素材页做匹配度测试，无论过没过阈值都返回分数。
"""
import time

import cv2
import numpy as np
import pyautogui


class Matcher:
    def __init__(self, threshold: float = 0.006):
        self.threshold = threshold

    # ---------- 截图 ----------
    @staticmethod
    def grab_screen() -> np.ndarray:
        """当前全屏截图，返回 BGR ndarray。"""
        shot = pyautogui.screenshot()
        return cv2.cvtColor(np.array(shot), cv2.COLOR_RGB2BGR)

    # ---------- 匹配 ----------
    @staticmethod
    def raw_score(screen: np.ndarray, template: np.ndarray):
        """返回 (min_val, 中心坐标)。不做阈值判断。"""
        if screen is None or template is None:
            return None, None
        th, tw = template.shape[:2]
        if screen.shape[0] < th or screen.shape[1] < tw:
            return None, None
        result = cv2.matchTemplate(screen, template, cv2.TM_SQDIFF_NORMED)
        min_val, _, min_loc, _ = cv2.minMaxLoc(result)
        cx = int(min_loc[0] + tw / 2)
        cy = int(min_loc[1] + th / 2)
        return float(min_val), (cx, cy)

    def find(self, screen: np.ndarray, template: np.ndarray, threshold: float | None = None):
        """命中返回 (x, y)，否则 None。"""
        thr = self.threshold if threshold is None else threshold
        min_val, center = self.raw_score(screen, template)
        if min_val is None or min_val > thr:
            return None
        return center

    def find_all(self, screen: np.ndarray, template: np.ndarray,
                 threshold: float | None = None, max_results: int = 50):
        """多目标匹配：返回 [(x, y, score), ...]，用于图标计数。"""
        thr = self.threshold if threshold is None else threshold
        if screen is None or template is None:
            return []
        th, tw = template.shape[:2]
        if screen.shape[0] < th or screen.shape[1] < tw:
            return []
        result = cv2.matchTemplate(screen, template, cv2.TM_SQDIFF_NORMED)
        loc = np.where(result <= thr)
        pts = []
        for y, x in zip(*loc[::-1]):
            pts.append((int(x + tw / 2), int(y + th / 2), float(result[y, x])))
        # 简单 NMS：按分数排序，去掉距离过近的点
        pts.sort(key=lambda p: p[2])
        kept = []
        for p in pts:
            if all((p[0] - k[0]) ** 2 + (p[1] - k[1]) ** 2 > (tw / 2) ** 2 + (th / 2) ** 2
                   for k in kept):
                kept.append(p)
            if len(kept) >= max_results:
                break
        return kept

    def test_live(self, template: np.ndarray):
        """素材页“匹配测试”：截当前屏幕，返回 {score, center, hit, threshold}。"""
        screen = self.grab_screen()
        min_val, center = self.raw_score(screen, template)
        return {"score": min_val, "center": center,
                "hit": min_val is not None and min_val <= self.threshold,
                "threshold": self.threshold, "ts": time.time()}
