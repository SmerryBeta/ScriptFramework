# 占位：core 引擎无头冒烟测试（由开发过程使用，正常启动不需要）
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from core.project import ProjectManager
from core.analysis import scan_references, check_all

pm = ProjectManager(Path(__file__).parent.parent / "projects")
print("projects:", pm.list_ids())
p = pm.get("party_animals")
print("events:", p.list_events())
print("images:", len(p.list_images()))

refs = scan_references(p)
imgs = set(p.list_images())
missing = sorted(k for k in refs if k not in imgs)
unused = sorted(imgs - set(refs))
print(f"referenced unique: {len(refs)}, missing: {missing}")
print(f"unused images: {unused}")

issues = check_all(p)
print(f"issues: {len(issues)}")
for i in issues[:12]:
    print("  -", i.file, i.line_no, i.severity, i.message)
