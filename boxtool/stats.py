"""识别结果按日汇总、CSV 导出。"""
import csv
import os
import re
from datetime import datetime

DATE_DIR = re.compile(r"(\d{4})[.\-_](\d{1,2})[.\-_](\d{1,2})")


def date_of(path: str) -> str:
    """从路径中提取日期目录（如 2026.09.25_PicLogger → 2026.09.25）。"""
    m = DATE_DIR.search(path.replace("\\", "/"))
    if m:
        return f"{m.group(1)}.{int(m.group(2)):02d}.{int(m.group(3)):02d}"
    return "未知日期"


def aggregate(results: dict) -> list[dict]:
    """results: {path: {"prize":..,"num":..}} → 按日期汇总行（按日期升序）。"""
    days: dict[str, dict] = {}
    for path, entry in results.items():
        d = date_of(path)
        row = days.setdefault(d, {"date": d, "饼干": 0, "猛兽钱钱": 0, "扭蛋币": 0,
                                  "valid": 0, "invalid": 0})
        prize = entry.get("prize")
        num = int(entry.get("num") or 0)
        if prize in ("饼干", "猛兽钱钱", "扭蛋币"):
            row[prize] += num
            row["valid"] += 1
        else:
            row["invalid"] += 1
    return [days[k] for k in sorted(days.keys())]


def export_csv(rows: list[dict], path: str):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["日期", "饼干", "猛兽钱钱", "扭蛋币", "有效识别数", "未识别数"])
        for r in rows:
            w.writerow([r["date"], r["饼干"], r["猛兽钱钱"], r["扭蛋币"],
                        r["valid"], r["invalid"]])


def month_of(date_str: str) -> str:
    return date_str.rsplit(".", 1)[0] if "." in date_str else date_str
