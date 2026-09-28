"""脚本静态分析：素材引用统计 + DSL 语法检查。

被 脚本编辑器（检查面板）与 素材管理页（引用次数）共用。
"""
import os
import re
from dataclasses import dataclass, field
from typing import Dict, List

IMAGE_TOKEN = re.compile(r"([\w./\\\-]+\.(?:png|jpg|jpeg))", re.IGNORECASE)
EVENT_TOKEN = re.compile(r"\{(.*?)}-")
ATOM_PREFIXES = ("$sleep", "$print", "$l_p", "$l_r", "$r_p", "$r_r",
                 "$scroll", "$write", "$k_p", "$k_r")
COORD_ATOM = re.compile(r"^\$(?:l|r)_[pr]-(\d+),(\d+)$")


@dataclass
class Ref:
    file: str          # 事件名（不含 .txt）
    line_no: int       # 1-based
    text: str


@dataclass
class Issue:
    file: str
    line_no: int
    severity: str      # "error" | "warn"
    message: str


def read_lines(project, event_name: str) -> list[tuple[int, str]]:
    """读取事件脚本全部行（含注释），返回 [(行号, 原文)]。"""
    path = project.event_path(event_name)
    try:
        with open(path, encoding="utf-8") as f:
            return [(i + 1, ln.rstrip("\n")) for i, ln in enumerate(f.readlines())]
    except OSError:
        return []


def scan_references(project) -> Dict[str, List[Ref]]:
    """统计每张素材图被哪些脚本哪些行引用。

    返回 {图片文件名: [Ref(...)]}；反向也用于计算"被引用但缺失"的图。
    """
    refs: Dict[str, List[Ref]] = {}
    for event in project.list_events():
        for line_no, text in read_lines(project, event):
            stripped = text.strip()
            if not stripped or stripped.startswith("#") or stripped.startswith("$"):
                continue
            for m in IMAGE_TOKEN.finditer(stripped):
                name = os.path.basename(m.group(1)).replace("\\", "/").split("/")[-1]
                refs.setdefault(name, []).append(Ref(event, line_no, stripped))
    return refs


def check_script(project, event_name: str) -> List[Issue]:
    """检查单个事件脚本，返回问题列表。"""
    issues: List[Issue] = []
    images = set(project.list_images())
    events = set(project.list_events())

    for line_no, text in read_lines(project, event_name):
        line = text.strip()
        if not line or line.startswith("#"):
            continue

        if line.startswith("$"):
            issues.extend(_check_atom(event_name, line_no, line))
            continue

        m = EVENT_TOKEN.search(line)
        if m and m.group(1) not in events:
            issues.append(Issue(event_name, line_no, "error",
                                f"子事件不存在：{m.group(1)}.txt"))

        imgs = IMAGE_TOKEN.findall(line)
        if not imgs:
            issues.append(Issue(event_name, line_no, "warn",
                                "无法识别的行（既非原子操作也无图片路径）"))
            continue
        for token in imgs:
            name = os.path.basename(token)
            if name not in images:
                issues.append(Issue(event_name, line_no, "error",
                                    f"素材图缺失：{name}"))

        # 超时段合法性
        head = EVENT_TOKEN.sub("", line)
        parts = head.split("-")
        if len(parts) >= 3 and imgs:
            try:
                float(parts[-1])
            except ValueError:
                issues.append(Issue(event_name, line_no, "warn",
                                    f"超时段“{parts[-1]}”不是数字"))

        # 键名
        key = parts[0].strip().lower() if parts else ""
        if m is None and key == "":
            issues.append(Issue(event_name, line_no, "error", "缺少按键名"))
    return issues


def check_all(project) -> List[Issue]:
    out: List[Issue] = []
    for event in project.list_events():
        out.extend(check_script(project, event))
    return out


def _check_atom(event_name: str, line_no: int, line: str) -> List[Issue]:
    if not line.startswith(ATOM_PREFIXES):
        return [Issue(event_name, line_no, "error", f"未知的原子操作：{line.split('-')[0]}")]
    if line.startswith(("$l_p", "$l_r", "$r_p", "$r_r")):
        if not COORD_ATOM.match(line):
            return [Issue(event_name, line_no, "error", f"坐标格式错误（应为 $l_p-x,y）：{line}")]
    elif line.startswith("$sleep"):
        try:
            float(line.split("-", 1)[1])
        except (IndexError, ValueError):
            return [Issue(event_name, line_no, "error", "$sleep 需要秒数，如 $sleep-1.5")]
    elif line.startswith("$scroll"):
        try:
            int(line.split("-", 1)[1].replace("&", "-"))
        except (IndexError, ValueError):
            return [Issue(event_name, line_no, "error", "$scroll 需要整数幅度，负数用 & 如 $scroll-&1")]
    return []
