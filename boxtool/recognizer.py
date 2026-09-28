"""箱子/奖励截图识别。

两种模式：
  ocr      PaddleOCR 识别文字（饼干x3 / 猛兽钱钱 / 扭蛋币…），沿用旧版
           img_for_log/ocr_analysis.py 的解析规则
  template 纯模板匹配：统计 coin/biscuit/money 图标出现次数（轻量、离线）

结果缓存在 boxtool/results.json（键 = 图片绝对路径），重复识别自动跳过，
未识别成功的文件会重试。
"""
import json
import os
import re
import threading
import time

import cv2
import numpy as np

PRIZES = ("饼干", "猛兽钱钱", "扭蛋币")
TEMPLATE_FILES = {"饼干": "biscuit.png", "猛兽钱钱": "money.png", "扭蛋币": "coin.png"}
TEMPLATE_THRESHOLD = 0.02      # 图标计数用宽松阈值
IMG_EXTS = (".jpg", ".jpeg", ".png", ".bmp")

_ocr = None
_ocr_failed = False
_ocr_lock = threading.Lock()


def ocr_available() -> bool:
    """PaddleOCR 是否可用（不可用时页面自动降级为模板模式）。"""
    return get_ocr() is not None


def get_ocr():
    global _ocr, _ocr_failed
    if _ocr is not None or _ocr_failed:
        return _ocr
    with _ocr_lock:
        if _ocr is None and not _ocr_failed:
            try:
                from paddleocr import PaddleOCR
                _ocr = PaddleOCR(use_angle_cls=True, lang="ch", show_log=False)
            except Exception:
                _ocr_failed = True
    return _ocr


# ---------- OCR 解析（规则来自旧版 ocr_analysis.py） ----------
def parse_prize(text: str):
    """返回 (prize, num) 或 None。"""
    pattern = re.compile(r"(.+?)[×xX](.+?)(?:\n|$)")
    m = pattern.search(text)
    if m:
        name = m.group(1)
        try:
            num = int(m.group(2).replace("o", "0").replace("O", "0"))
        except ValueError:
            num = 1
        return _match_prize(name, num)
    # 无 ×N 后缀：扭蛋币默认 1，其余无法判定
    if "扭蛋币" in text or "扭蛋市" in text:
        return "扭蛋币", 1
    for p in PRIZES:
        if p in text:
            return p, 1
    return None


def _match_prize(name: str, num: int):
    if "饼干" in name:
        return "饼干", num
    if "猛兽钱钱" in name or "钱钱" in name:
        return "猛兽钱钱", num
    if "扭蛋币" in name or "扭蛋市" in name or "硬币" in name:
        return "扭蛋币", num
    return None


def _ocr_text(img_path: str) -> str:
    ocr = get_ocr()
    if ocr is None:
        return ""
    try:
        result = ocr.ocr(img_path, cls=True)
        text = ""
        for line in result or []:
            for word in line or []:
                text += word[1][0] + "\n"
        return text
    except Exception:
        return ""


# ---------- 模板匹配计数 ----------
def _load_templates(templates_dir: str) -> dict:
    out = {}
    for prize, fname in TEMPLATE_FILES.items():
        path = os.path.join(templates_dir, fname)
        if os.path.exists(path):
            img = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)
            if img is not None:
                out[prize] = img
    return out


def _count_by_template(img_path: str, templates: dict) -> tuple[str, int] | None:
    img = cv2.imdecode(np.fromfile(img_path, dtype=np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        return None
    best, best_n = None, 0
    for prize, tpl in templates.items():
        th, tw = tpl.shape[:2]
        if img.shape[0] < th or img.shape[1] < tw:
            continue
        res = cv2.matchTemplate(img, tpl, cv2.TM_SQDIFF_NORMED)
        n = int((res <= TEMPLATE_THRESHOLD).sum())
        if n > best_n:
            best, best_n = prize, n
    return (best, best_n) if best else None


# ---------- 结果缓存 ----------
class ResultStore:
    def __init__(self, path: str):
        self.path = path
        self.data: dict = {}
        self._load()

    def _load(self):
        if os.path.exists(self.path):
            try:
                with open(self.path, encoding="utf-8") as f:
                    self.data = json.load(f)
            except (OSError, json.JSONDecodeError):
                self.data = {}

    def save(self):
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(self.data, f, ensure_ascii=False)

    def get(self, key: str):
        return self.data.get(key)

    def put(self, key: str, value: dict):
        self.data[key] = value

    def all(self) -> dict:
        return self.data


# ---------- 主入口 ----------
def list_image_files(folder: str) -> list[str]:
    out = []
    for name in sorted(os.listdir(folder)):
        if name.lower().endswith(IMG_EXTS):
            out.append(os.path.join(folder, name))
    return out


def recognize_folder(folder: str, mode: str, store: ResultStore,
                     progress=None, cancelled=None) -> dict:
    """识别一个目录下全部截图。返回 {绝对路径: 结果dict}。

    mode: "ocr" | "template"
    progress: 回调 done, total
    cancelled: 回调 → True 时中止
    """
    templates = _load_templates(os.path.join(os.path.dirname(__file__), "templates"))
    files = list_image_files(folder)
    results = {}
    for i, path in enumerate(files):
        if cancelled and cancelled():
            break
        key = os.path.abspath(path)
        cached = store.get(key)
        if cached and cached.get("prize"):
            results[key] = cached
            if progress:
                progress(i + 1, len(files))
            continue
        entry = {"file": os.path.basename(path), "prize": None, "num": 0,
                 "raw": "", "mode": mode, "ts": time.strftime("%Y-%m-%d %H:%M:%S")}
        if mode == "ocr" and get_ocr() is not None:
            text = _ocr_text(path)
            entry["raw"] = text[:200]
            parsed = parse_prize(text)
            if parsed:
                entry["prize"], entry["num"] = parsed
        if entry["prize"] is None and templates:
            parsed = _count_by_template(path, templates)
            if parsed:
                entry["prize"], entry["num"] = parsed
                entry["mode"] = "template"
        results[key] = entry
        store.put(key, entry)
        if progress:
            progress(i + 1, len(files))
    store.save()
    return results
