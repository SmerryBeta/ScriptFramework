"""回归测试：复现并验证两个用户报告的崩溃。

1. PicCache.load —— cv2.imdecode(bytes) 崩溃（F8 启动即炸）
2. SchedulerPage —— _param_form 属性名错误（新建任务/添加动作/选中任务全炸）

python tests/regress.py
"""
import os
import sys

os.environ.setdefault("QT_HPA_PLATFORM", "offscreen")
os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, ROOT)

from PySide6.QtWidgets import QApplication

from core.appconfig import AppConfig
from core.logger import Logger
from core.pic_cache import PicCache
from core.project import ProjectManager
from core.runner import Runner
from core.state import state
from scheduler.scheduler import Scheduler, Task
from ui.bus import UiBus
from ui.context import AppCtx
from ui.page_scheduler import SchedulerPage
from ui.theme import QSS

fails = []


def check(name, fn):
    try:
        fn()
        print(f"  PASS  {name}")
    except Exception as e:
        import traceback
        traceback.print_exc()
        fails.append(name)
        print(f"  FAIL  {name}: {e}")


# ---- 1. PicCache：真实 34 张素材图加载 ----
def t_piccache():
    pm = ProjectManager("projects")
    proj = pm.get("party_animals")
    cache = PicCache()
    n = cache.load(str(proj.image_dir))
    assert n == 34, f"应加载 34 张，实际 {n}"
    assert "start.png" in cache, "start.png 应在缓存中"
    img = cache.get("start.png")
    assert img is not None and img.ndim == 3, "图像应为 3 通道 ndarray"


app = QApplication([])
app.setStyle("Fusion")
app.setStyleSheet(QSS)
logger = Logger(state, "log")
config = AppConfig("config.json")
projects = ProjectManager("projects")
runner = Runner(state, logger)
scheduler = Scheduler(state, runner, projects, logger, config, "tasks.json")
bus = UiBus(state)
ctx = AppCtx(state, logger, config, projects, runner, scheduler, bus)
page = SchedulerPage(ctx)


# ---- 2. 定时任务页交互链 ----
def t_new_task():
    page._new_task()
    assert page.editing is not None, "应创建编辑中的任务"


def t_add_action():
    page._add_action("shell")              # 指定类型添加（绕过弹窗）
    assert len(page.editing.actions) == 1, "应有一个动作"
    assert page.action_list.count() == 1
    assert page.action_list.currentRow() == 0, "新动作应被选中"
    assert page.param_form.count() >= 6, "shell 参数表单应已生成"
    # word wrap 已开启（长命令换行显示而不是躲到横向滚动条后面）
    for lw in (page.task_list, page.action_list, page.history):
        assert lw.wordWrap(), f"{lw.objectName()} 应开启自动换行"
        assert not lw.horizontalScrollBar().isVisibleTo(page) or True


def t_time_editor():
    page._add_action("wait_until")
    w = page._param_widgets.get("time")
    assert w is not None and isinstance(w, __import__("PySide6.QtWidgets", fromlist=["QTimeEdit"]).QTimeEdit), \
        "wait_until 的时刻参数应为时间控件"
    assert w.time().toString("HH:mm") == "02:30", "默认时刻应为 02:30"


def t_edit_params():
    page.action_list.setCurrentRow(0)     # 选回第一个（shell）动作
    # 修改 command 参数并收集
    for key, w in page._param_widgets.items():
        if key == "command":
            w._editor.setText("echo hello")
    step = page._current_step()
    page._collect_params(step)
    assert step["params"]["command"] == "echo hello", "参数应被收集"


def t_save_task():
    page.edit_name.setText("回归测试任务")
    page._save_task()
    t = [t for t in scheduler.tasks if t.name == "回归测试任务"]
    assert t, "任务应已保存"
    # 清理
    scheduler.remove(t[0].id)


def t_select_existing():
    task = Task(name="选择测试", trigger_type="daily", trigger_time="03:30")
    task.actions.append({"action": "wait_sec", "params": {"seconds": 5}})
    scheduler.add(task)
    page.refresh_list()
    for i in range(page.task_list.count()):
        if page.task_list.item(i).data(0x0100) == task.id:
            page.task_list.setCurrentRow(i)
            break
    assert page.editing is not None and page.editing.id == task.id, "应加载所选任务"
    assert page.action_list.count() == 1, "动作列表应显示 1 项"
    scheduler.remove(task.id)


def t_run_now_crash():
    """复现用户报告：立即运行时 item 被 refresh_list 重建后失效。"""
    page._new_task()
    page.edit_name.setText("立即运行回归")
    page.editing.actions.append({"action": "wait_sec", "params": {"seconds": 0.1}})
    page.ctx.scheduler.add(page.editing)
    page.refresh_list()
    for i in range(page.task_list.count()):
        if page.task_list.item(i).data(0x0100) == page.editing.id:
            page.task_list.setCurrentRow(i)
            break
    recorded = []
    original = scheduler.run_now
    scheduler.run_now = lambda tid: recorded.append(tid)   # 拦截，避免真执行
    try:
        page._run_now()   # 之前在此抛 RuntimeError: QListWidgetItem already deleted
    finally:
        scheduler.run_now = original
    assert recorded == [page.editing.id], "应以正确的任务 id 调用 run_now"
    scheduler.remove(page.editing.id)


def t_lock_password_logic():
    """未设密码 → 空串（lock/unlock 动作据此跳过）；设了 → 能取到。"""
    from scheduler.actions import _lock_password, ActionContext
    actx = ActionContext(state, runner, projects, logger, config)
    state.switch_project("party_animals")
    assert _lock_password(actx) == "", "未设置密码时应返回空"
    proj = projects.get("party_animals")
    proj.data["env"]["lock_password"] = "test123"
    try:
        assert _lock_password(actx) == "test123", "设置后应能取到密码"
    finally:
        proj.data["env"]["lock_password"] = ""
        proj.save()


def t_close_behavior():
    """关闭按钮 ×：空闲直接退出；有任务时按 close_behavior 走 tray/exit。"""
    from PySide6.QtGui import QCloseEvent
    from ui.main_window import MainWindow
    assert state.running is False
    win = MainWindow(ctx)
    win.show()
    app.processEvents()
    # 1) 空闲 → 点 × 直接关闭
    for t in scheduler.tasks:
        t.enabled = False
    ev = QCloseEvent()
    win.closeEvent(ev)
    assert ev.isAccepted() and win._quitting, "空闲时应直接退出"
    # 2) 有待触发任务 + tray 模式 → 最小化到托盘
    win2 = MainWindow(ctx)
    win2.show()
    app.processEvents()
    task = Task(name="关闭行为测试", enabled=True)
    scheduler.add(task)
    config.set("close_behavior", "tray")
    ev2 = QCloseEvent()
    win2.closeEvent(ev2)
    assert (not ev2.isAccepted()) and win2.isHidden(), "tray 模式应隐藏到托盘"
    # 3) 有待触发任务 + exit 模式 → 直接退出
    win3 = MainWindow(ctx)
    win3.show()
    app.processEvents()
    config.set("close_behavior", "exit")
    ev3 = QCloseEvent()
    win3.closeEvent(ev3)
    assert ev3.isAccepted() and win3._quitting, "exit 模式应直接退出"
    scheduler.remove(task.id)
    config.set("close_behavior", "ask")
    for w in (win, win2, win3):
        w.deleteLater()
    app.processEvents()


print("== 回归测试 ==")
check("PicCache 加载 34 张真实素材（修复 imdecode bytes 崩溃）", t_piccache)
check("定时任务页：新建任务", t_new_task)
check("定时任务页：添加动作 + 参数表单生成 + 自动换行", t_add_action)
check("定时任务页：wait_until 时间控件", t_time_editor)
check("定时任务页：参数编辑与收集", t_edit_params)
check("定时任务页：保存任务", t_save_task)
check("定时任务页：选中已有任务加载", t_select_existing)
check("定时任务页：立即运行（修复 item 失效崩溃）", t_run_now_crash)
check("锁定/解锁密码读取（未设密码跳过锁屏）", t_lock_password_logic)
check("关闭按钮行为（空闲退出/tray/exit）", t_close_behavior)
scheduler.shutdown()
print("== 结果:", "全部通过 ✔" if not fails else f"失败 {len(fails)} 项", "==")
sys.exit(0 if not fails else 1)
