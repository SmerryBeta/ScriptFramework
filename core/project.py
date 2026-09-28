"""项目（Project）= 一个游戏/任务的完整工作区。

projects/<id>/project.json + event/ + target_image/ + scripts/
core 引擎只读通用键（main/delay/beep/anti_afk_interval/match_threshold...），
env 里的内容属于项目私有，供定时动作、bat 模板等使用。
"""
import copy
import json
import os
from pathlib import Path

PROJECT_DEFAULTS = {
    "name": "",
    "main": "event/main.txt",
    "delay": 0.0,
    "beep": True,
    "anti_afk_interval": 5.0,      # 防挂机点击间隔秒数，0 = 关闭
    "match_threshold": 0.006,      # TM_SQDIFF_NORMED 上限，越小越严格
    "line_timeout_warn": 60,       # 单行等待多久后告警（秒）
    "screenshot_prefixes": ["continue"],  # 命中这些前缀的图片时自动截图记奖励
    "env": {},                     # 项目私有配置（steam路径/窗口标题/密码...）
}


class Project:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.data: dict = copy.deepcopy(PROJECT_DEFAULTS)
        self.load()

    # ---------- 基本属性 ----------
    @property
    def id(self) -> str:
        return self.root.name

    @property
    def name(self) -> str:
        return self.data.get("name") or self.id

    @property
    def event_dir(self) -> Path:
        return self.root / "event"

    @property
    def image_dir(self) -> Path:
        return self.root / "target_image"

    @property
    def scripts_dir(self) -> Path:
        return self.root / "scripts"

    def env(self, key: str, default: str = "") -> str:
        return str(self.data.get("env", {}).get(key, default))

    # ---------- 持久化 ----------
    @property
    def config_path(self) -> Path:
        return self.root / "project.json"

    def load(self):
        if self.config_path.exists():
            try:
                with open(self.config_path, encoding="utf-8") as f:
                    user = json.load(f)
                _deep_merge(self.data, user)
            except (OSError, json.JSONDecodeError) as e:
                raise RuntimeError(f"项目配置损坏 {self.config_path}: {e}")

    def save(self):
        self.root.mkdir(parents=True, exist_ok=True)
        for sub in ("event", "target_image", "scripts"):
            (self.root / sub).mkdir(exist_ok=True)
        with open(self.config_path, "w", encoding="utf-8") as f:
            json.dump(self.data, f, ensure_ascii=False, indent=2)

    # ---------- 目录列举 ----------
    def list_events(self) -> list[str]:
        d = self.event_dir
        if not d.exists():
            return []
        return sorted(p.stem for p in d.glob("*.txt"))

    def event_path(self, name: str) -> Path:
        return self.event_dir / (name if name.endswith(".txt") else name + ".txt")

    def list_images(self) -> list[str]:
        d = self.image_dir
        if not d.exists():
            return []
        return sorted(p.name for p in d.iterdir()
                      if p.is_file() and p.suffix.lower() in (".png", ".jpg", ".jpeg"))

    def image_path(self, name: str) -> Path:
        return self.image_dir / name

    def main_event_rel(self) -> str:
        return str(self.data.get("main", "event/main.txt"))


def _deep_merge(base: dict, override: dict):
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _deep_merge(base[k], v)
        else:
            base[k] = v


class ProjectManager:
    def __init__(self, projects_root: Path):
        self.root = Path(projects_root)
        self.root.mkdir(parents=True, exist_ok=True)
        self._cache: dict[str, Project] = {}

    def list_ids(self) -> list[str]:
        ids = [p.name for p in self.root.iterdir()
               if p.is_dir() and (p / "project.json").exists()]
        return sorted(ids)

    def list_projects(self) -> list[Project]:
        return [self.get(pid) for pid in self.list_ids()]

    def get(self, project_id: str) -> Project:
        if project_id not in self._cache:
            self._cache[project_id] = Project(self.root / project_id)
        return self._cache[project_id]

    def create(self, folder_id: str, display_name: str = "") -> Project:
        folder_id = "".join(c for c in folder_id.strip() if c not in '\\/:*?"<>|')
        if not folder_id:
            raise ValueError("项目文件夹名不能为空")
        root = self.root / folder_id
        if root.exists():
            raise ValueError(f"项目 {folder_id} 已存在")
        proj = Project(root)
        proj.data["name"] = display_name or folder_id
        proj.data["main"] = "event/main.txt"
        proj.data["env"] = {}
        proj.save()
        # 生成一个最小可跑的示例 main
        main_txt = proj.event_path("main")
        if not main_txt.exists():
            main_txt.write_text("# 示例：识别 start.png 并左键点击它\n"
                                "# Left-target_image/start.png\n", encoding="utf-8")
        self._cache[folder_id] = proj
        return proj

    def reload_all(self):
        self._cache.clear()
