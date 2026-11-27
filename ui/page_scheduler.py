"""定时任务页：任务列表 + 触发器/动作编排 + 执行历史。"""
from datetime import datetime

from PySide6.QtCore import QDate, QSize, QTime, Qt, QTimer
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDateEdit, QDialog,
                               QDialogButtonBox, QDoubleSpinBox, QFormLayout,
                               QGroupBox, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMenu, QMessageBox,
                               QPushButton, QSpinBox, QSplitter, QTimeEdit,
                               QVBoxLayout, QWidget)

from scheduler.actions import REGISTRY, ParamSpec
from scheduler.scheduler import TEMPLATES, TRIGGER_LABELS, DAILY, ONCE, INTERVAL, Task


class SchedulerPage(QWidget):
    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self.editing: Task | None = None
        self._param_widgets: dict[str, QWidget] = {}
        self._build_ui()
        ctx.bus.sig_sched.connect(lambda *_: self.refresh_list())
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._update_countdowns)
        self._timer.start()
        self.refresh_list()

    # ---------- UI ----------
    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        split = QSplitter(Qt.Horizontal)
        root.addWidget(split, 1)

        # 左：任务列表
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.addWidget(QLabel("定时任务"))
        self.task_list = QListWidget()
        self.task_list.itemSelectionChanged.connect(self._load_selected)
        self.task_list.itemChanged.connect(self._on_toggle)
        self.task_list.setWordWrap(True)
        self.task_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        lv.addWidget(self.task_list, 1)
        row = QHBoxLayout()
        btn_new = QPushButton("新建")
        btn_new.clicked.connect(self._new_task)
        btn_tpl = QPushButton("模板")
        btn_tpl.clicked.connect(self._show_templates)
        btn_run = QPushButton("立即试跑")
        btn_run.setToolTip("不等定时时间，立刻执行一次该任务（测试动作用）")
        btn_run.setObjectName("primary")
        btn_run.clicked.connect(self._run_now)
        btn_cancel = QPushButton("取消")
        btn_cancel.clicked.connect(self._cancel)
        btn_del = QPushButton("删除")
        btn_del.setObjectName("danger")
        btn_del.clicked.connect(self._delete)
        for b in (btn_new, btn_tpl, btn_run, btn_cancel, btn_del):
            row.addWidget(b)
        lv.addLayout(row)
        lv.addWidget(QLabel("执行历史"))
        self.history = QListWidget()
        self.history.setMaximumHeight(140)
        self.history.setWordWrap(True)
        self.history.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        lv.addWidget(self.history)
        split.addWidget(left)

        # 右：编辑器
        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(8, 0, 0, 0)

        info = QGroupBox("任务")
        form = QFormLayout(info)
        self.edit_name = QLineEdit()
        self.edit_name.setPlaceholderText("任务名称")
        self.combo_trigger = QComboBox()
        for k, v in TRIGGER_LABELS.items():
            self.combo_trigger.addItem(v, k)
        self.combo_trigger.currentIndexChanged.connect(self._trigger_changed)
        trig_row = QHBoxLayout()
        self.time_edit = QTimeEdit()
        self.time_edit.setDisplayFormat("HH:mm")
        self.date_edit = QDateEdit()
        self.date_edit.setDisplayFormat("yyyy-MM-dd")
        self.date_edit.setDate(QDate.currentDate())
        self.spin_interval = QSpinBox()
        self.spin_interval.setRange(30, 86400 * 30)
        self.spin_interval.setValue(3600)
        self.spin_interval.setSuffix(" 秒")
        self.lbl_trig_hint = QLabel("")
        self.lbl_trig_hint.setObjectName("muted")
        trig_row.addWidget(self.combo_trigger)
        trig_row.addWidget(self.time_edit)
        trig_row.addWidget(self.date_edit)
        trig_row.addWidget(self.spin_interval)
        form.addRow("名称", self.edit_name)
        form.addRow("触发", trig_row)
        self.chk_enabled = QCheckBox("启用")
        form.addRow("", self.chk_enabled)
        form.addRow("", self.lbl_trig_hint)
        rv.addWidget(info)

        actions_box = QGroupBox("动作序列（从上到下依次执行）")
        av = QVBoxLayout(actions_box)
        self.action_list = QListWidget()
        self.action_list.currentRowChanged.connect(self._load_action_params)
        self.action_list.setMinimumHeight(110)
        self.action_list.setWordWrap(True)
        self.action_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        av.addWidget(self.action_list)
        arow = QHBoxLayout()
        btn_add = QPushButton("＋ 添加动作…")
        btn_add.clicked.connect(lambda: self._add_action())
        btn_up = QPushButton("↑ 上移")
        btn_up.setToolTip("把选中的动作往前挪，越靠上越先执行")
        btn_up.clicked.connect(lambda: self._move_action(-1))
        btn_down = QPushButton("↓ 下移")
        btn_down.setToolTip("把选中的动作往后挪")
        btn_down.clicked.connect(lambda: self._move_action(1))
        btn_rm = QPushButton("移除")
        btn_rm.clicked.connect(self._remove_action)
        for b in (btn_add, btn_up, btn_down, btn_rm):
            arow.addWidget(b)
        arow.addStretch()
        av.addLayout(arow)
        tip = QLabel("点「添加动作」选类型 → 选中列表里的动作 → 在下方编辑参数")
        tip.setObjectName("muted")
        av.addWidget(tip)

        self.param_form = QFormLayout()
        self.param_form.addRow("", QLabel("选择动作后可编辑参数"))
        wrap = QWidget()
        wrap.setLayout(self.param_form)
        av.addWidget(wrap, 1)

        srow = QHBoxLayout()
        btn_save = QPushButton("保存")
        btn_save.setObjectName("primary")
        btn_save.clicked.connect(self._save_task)
        btn_run2 = QPushButton("保存并立即试跑")
        btn_run2.setToolTip("保存后不等定时时间、立刻执行一次（测试动作序列用）")
        btn_run2.clicked.connect(self._save_and_run)
        srow.addStretch()
        srow.addWidget(btn_save)
        srow.addWidget(btn_run2)
        av.addLayout(srow)
        rv.addWidget(actions_box, 1)
        split.addWidget(right)
        split.setStretchFactor(0, 1)
        split.setStretchFactor(1, 2)

    # ---------- 列表 ----------
    def refresh_list(self):
        sch = self.ctx.scheduler
        current_id = None
        item = self.task_list.currentItem()
        if item:
            current_id = item.data(Qt.UserRole)
        self.task_list.blockSignals(True)
        self.task_list.clear()
        for t in sch.tasks:
            it = QListWidgetItem()
            it.setData(Qt.UserRole, t.id)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if t.enabled else Qt.Unchecked)
            self.task_list.addItem(it)
            self._render_item(it, t)
        self.task_list.blockSignals(False)
        if current_id:
            for i in range(self.task_list.count()):
                if self.task_list.item(i).data(Qt.UserRole) == current_id:
                    self.task_list.setCurrentRow(i)
        self._refresh_history()

    def _render_item(self, item, task: Task):
        running = task.id in self.ctx.scheduler.running_task_ids()
        head = f"▶ {task.name}" if running else task.name
        nxt = task.next_run()
        if running:
            phase = (getattr(task, "_phase", "") or "").strip()
            tail = f"{phase}…" if phase else "执行中…"
        elif not task.enabled:
            tail = "已停用"
        elif nxt is None:
            tail = "（触发时间已过/无效）"
        else:
            delta = nxt - datetime.now()
            total = int(delta.total_seconds())
            if total >= 86400:
                tail = f"下次 {nxt:%m-%d %H:%M}（{total // 86400}天{(total % 86400) // 3600}小时后）"
            elif total >= 3600:
                tail = f"下次 {nxt:%H:%M}（{total // 3600}小时{(total % 3600) // 60}分后）"
            else:
                tail = f"下次 {nxt:%H:%M}（{total // 60}分{total % 60}秒后）"
        item.setText(f"{head}  ·  {task.summary()}\n{tail}"
                     + (f"  ·  上次：{task.last_result}" if task.last_result else ""))

    def _update_countdowns(self):
        sch = self.ctx.scheduler
        for i in range(self.task_list.count()):
            item = self.task_list.item(i)
            t = sch.get(item.data(Qt.UserRole))
            if t:
                self._render_item(item, t)

    def _on_toggle(self, item):
        sch = self.ctx.scheduler
        t = sch.get(item.data(Qt.UserRole))
        if t:
            t.enabled = item.checkState() == Qt.Checked
            sch.save()
            sch._notify()

    def _refresh_history(self):
        self.history.clear()
        for h in self.ctx.scheduler.history[:30]:
            self.history.addItem(f"{h['time'].replace('T', ' ')}  {h['task']}  →  {h['result']}")

    # ---------- 编辑 ----------
    def _load_selected(self):
        item = self.task_list.currentItem()
        if item is None:
            return
        t = self.ctx.scheduler.get(item.data(Qt.UserRole))
        if t is None:
            return
        self.editing = t
        self.edit_name.setText(t.name)
        self.chk_enabled.setChecked(t.enabled)
        self.combo_trigger.setCurrentIndex(
            [DAILY, ONCE, INTERVAL].index(t.trigger_type) if t.trigger_type in (DAILY, ONCE, INTERVAL) else 0)
        try:
            parts = t.trigger_time.split(":")
            hh, mm = int(parts[0]), int(parts[1]) if len(parts) > 1 else 0
        except (ValueError, IndexError):
            hh, mm = 0, 0
        self.time_edit.setTime(QTime(hh % 24, mm % 60))
        if t.trigger_date:
            try:
                y, m, d = map(int, t.trigger_date.split("-"))
                self.date_edit.setDate(QDate(y, m, d))
            except ValueError:
                pass
        self.spin_interval.setValue(max(30, t.interval_sec))
        self._trigger_changed()
        self._reload_actions()

    def _trigger_changed(self, *_):
        typ = self.combo_trigger.currentData()
        self.time_edit.setVisible(typ != INTERVAL)
        self.date_edit.setVisible(typ == ONCE)
        self.spin_interval.setVisible(typ == INTERVAL)
        self.lbl_trig_hint.setText({
            DAILY: "每天到点触发，错过会顺延到明天同一时刻",
            ONCE: "只触发一次；可手动“立即运行”重复调试",
            INTERVAL: "每隔 N 秒循环触发（最短 30 秒）",
        }.get(typ, ""))

    # ---------- 动作编辑 ----------
    def _reload_actions(self):
        self.action_list.clear()
        if not self.editing:
            return
        for i, step in enumerate(self.editing.actions):
            spec = REGISTRY.get(step.get("action"))
            label = f"{i + 1}. {spec.label if spec else step.get('action')}"
            if step.get("params", {}).get("command"):
                label += f"  ({step['params']['command']})"
            self.action_list.addItem(label)
        self._clear_param_form()

    def _current_step(self) -> dict | None:
        if self.editing and 0 <= self.action_list.currentRow() < len(self.editing.actions):
            return self.editing.actions[self.action_list.currentRow()]
        return None

    def _pick_action(self) -> str:
        """动作选择弹窗：每个动作带说明。返回 action id，取消返回空。"""
        dlg = QDialog(self)
        dlg.setWindowTitle("添加动作")
        dlg.resize(430, 380)
        v = QVBoxLayout(dlg)
        lw = QListWidget()
        lw.setWordWrap(True)
        lw.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        for spec in REGISTRY.values():
            item = QListWidgetItem(f"{spec.label}\n{spec.desc}")
            item.setData(Qt.UserRole, spec.id)
            item.setSizeHint(QSize(lw.width() - 20, 52))
            lw.addItem(item)
        lw.setCurrentRow(0)
        lw.itemDoubleClicked.connect(lambda _: dlg.accept())
        v.addWidget(lw)
        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btns.accepted.connect(dlg.accept)
        btns.rejected.connect(dlg.reject)
        v.addWidget(btns)
        if dlg.exec() != QDialog.Accepted or lw.currentItem() is None:
            return ""
        return lw.currentItem().data(Qt.UserRole)

    def _add_action(self, action_id: str = None):
        if self.editing is None:
            self._new_task()
            if self.editing is None:
                return
        if not action_id:
            action_id = self._pick_action()
            if not action_id:
                return
        spec = REGISTRY[action_id]
        params = {p.key: p.default for p in spec.params}
        # project 类型默认当前项目
        for p in spec.params:
            if p.type == "project" and not params.get(p.key):
                params[p.key] = self.ctx.state.current_project_id
        self.editing.actions.append({"action": action_id, "params": params})
        self._reload_actions()
        self.action_list.setCurrentRow(len(self.editing.actions) - 1)

    def _remove_action(self):
        step = self._current_step()
        if step and self.editing:
            self.editing.actions.remove(step)
            self._reload_actions()

    def _move_action(self, delta: int):
        if not self.editing:
            return
        row = self.action_list.currentRow()
        new_row = row + delta
        if 0 <= row < len(self.editing.actions) and 0 <= new_row < len(self.editing.actions):
            self.editing.actions[row], self.editing.actions[new_row] = \
                self.editing.actions[new_row], self.editing.actions[row]
            self._reload_actions()
            self.action_list.setCurrentRow(new_row)

    def _load_action_params(self, row: int):
        self._clear_param_form()
        step = self._current_step()
        if step is None:
            return
        spec = REGISTRY.get(step.get("action"))
        if spec is None:
            return
        self._param_widgets = {}
        for p in spec.params:
            widget = self._make_param_editor(p, step["params"].get(p.key, p.default))
            self.param_form.addRow(p.label, widget)
            self._param_widgets[p.key] = widget

    def _clear_param_form(self):
        while self.param_form.count():
            item = self.param_form.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()
        self._param_widgets = {}

    def _make_param_editor(self, spec: ParamSpec, value) -> QWidget:
        if spec.type == "bool":
            w = QCheckBox()
            w.setChecked(bool(value))
            return w
        if spec.type == "int":
            w = QSpinBox()
            w.setRange(-1, 86400 * 7)
            w.setValue(int(value or 0))
            return w
        if spec.type == "float":
            w = QDoubleSpinBox()
            w.setRange(0, 86400 * 7)
            w.setDecimals(1)
            w.setValue(float(value or 0))
            return w
        if spec.type == "choice":
            w = QComboBox()
            for v, label in spec.choices:
                w.addItem(label, v)
            ix = w.findData(value)
            w.setCurrentIndex(ix if ix >= 0 else 0)
            return w
        if spec.type == "project":
            w = QComboBox()
            w.addItem("（当前项目）", "")
            for pid in self.ctx.projects.list_ids():
                w.addItem(pid, pid)
            ix = w.findData(value or "")
            w.setCurrentIndex(ix if ix >= 0 else 0)
            return w
        if spec.type == "time":
            w = QTimeEdit()
            w.setDisplayFormat("HH:mm")
            try:
                hh, mm = str(value or "00:00").split(":")[:2]
                w.setTime(QTime(int(hh) % 24, int(mm) % 60))
            except (ValueError, IndexError):
                w.setTime(QTime(0, 0))
            return w
        # str / path / password
        wrap = QWidget()
        lay = QHBoxLayout(wrap)
        lay.setContentsMargins(0, 0, 0, 0)
        edit = QLineEdit(str(value or ""))
        if spec.type == "password":
            edit.setEchoMode(QLineEdit.Password)
        lay.addWidget(edit)
        if spec.type == "path":
            btn = QPushButton("…")
            def browse():
                from PySide6.QtWidgets import QFileDialog
                path, _ = QFileDialog.getOpenFileName(self, "选择文件", "", "所有文件 (*);;脚本 (*.bat *.cmd)")
                if path:
                    edit.setText(path)
            btn.clicked.connect(browse)
            lay.addWidget(btn)
        if spec.hint:
            edit.setPlaceholderText(spec.hint)
        wrap._editor = edit          # 收集参数时取值用
        return wrap

    def _collect_params(self, step: dict):
        spec = REGISTRY.get(step.get("action"))
        if not spec:
            return
        for p in spec.params:
            w = self._param_widgets.get(p.key)
            if w is None:
                continue
            if isinstance(w, QCheckBox):
                step["params"][p.key] = w.isChecked()
            elif isinstance(w, QComboBox):
                step["params"][p.key] = w.currentData()
            elif isinstance(w, QTimeEdit):
                step["params"][p.key] = w.time().toString("HH:mm")
            elif isinstance(w, (QSpinBox, QDoubleSpinBox)):
                step["params"][p.key] = w.value()
            else:
                step["params"][p.key] = w._editor.text()

    # ---------- 保存 / 运行 ----------
    def _save_task(self):
        if self.editing is None:
            return
        step = self._current_step()
        if step:
            self._collect_params(step)
        t = self.editing
        t.name = self.edit_name.text().strip() or "未命名任务"
        t.enabled = self.chk_enabled.isChecked()
        t.trigger_type = self.combo_trigger.currentData()
        t.trigger_time = self.time_edit.time().toString("HH:mm")
        t.trigger_date = self.date_edit.date().toString("yyyy-MM-dd") if t.trigger_type == ONCE else ""
        t.interval_sec = self.spin_interval.value()
        self.ctx.scheduler.update(t)
        self.ctx.logger.info(f"定时任务已保存：{t.name}")
        self.refresh_list()

    def _save_and_run(self):
        self._save_task()
        if self.editing:
            self.ctx.scheduler.run_now(self.editing.id)

    def _new_task(self):
        t = Task(name="新任务", trigger_type=DAILY, trigger_time="12:00")
        self.editing = t
        self.edit_name.setText(t.name)
        self.chk_enabled.setChecked(True)
        # 重置触发控件，避免残留上一个任务的时间/类型
        self.combo_trigger.setCurrentIndex(0)
        self.time_edit.setTime(QTime(12, 0))
        self.date_edit.setDate(QDate.currentDate())
        self.spin_interval.setValue(3600)
        self._trigger_changed()
        self._reload_actions()
        self._clear_param_form()
        self.task_list.clearSelection()

    def _show_templates(self):
        btn = self.sender()
        menu = QMenu(self)
        for tpl in TEMPLATES:
            menu.addAction(tpl["label"], lambda m=tpl: self._import_template(m))
        menu.exec(btn.mapToGlobal(btn.rect().bottomLeft()))

    def _import_template(self, tpl):
        task = tpl["make"]()
        self.ctx.scheduler.add(task)
        self.ctx.logger.info(f"已导入模板w任务：{task.name}")
        self.refresh_list()

    def _confirm_test_run(self, name: str) -> bool:
        """手动试跑前确认——避免误点导致任务提前执行。"""
        return QMessageBox.question(
            self, "立即试跑",
            f"立刻试跑「{name}」？\n"
            f"会执行：解锁 → 重启游戏 → 点 retry → 启动脚本。\n"
            f"（试跑会跳过「等到 02:30 / 停止脚本 / 锁屏」，避免卡死）",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes

    def _run_now(self):
        item = self.task_list.currentItem()
        if item is None:
            return
        task_id = item.data(Qt.UserRole)   # 先取 id：_save_task 会重建列表使 item 失效
        task = self.ctx.scheduler.get(task_id)
        if task is not None and not self._confirm_test_run(task.name):
            return
        # 试跑不要把编辑器里可能过期的 shell/bat 写回磁盘；以调度器内存为准
        # （启动时已自动迁移旧 bat → restart_game）
        if self.editing is not None and self.editing.id == task_id:
            # 仅同步名称/触发器，动作以 scheduler 里已迁移的为准
            t = self.ctx.scheduler.get(task_id)
            if t is not None:
                self.editing.actions = list(t.actions)
            self._save_task()
        self.ctx.scheduler.run_now(task_id, test_mode=True)

    def _cancel(self):
        item = self.task_list.currentItem()
        if item:
            self.ctx.scheduler.cancel(item.data(Qt.UserRole))

    def _delete(self):
        item = self.task_list.currentItem()
        if item is None:
            return
        t = self.ctx.scheduler.get(item.data(Qt.UserRole))
        if t is None:
            return
        from PySide6.QtWidgets import QMessageBox
        if QMessageBox.question(self, "删除任务", f"确定删除定时任务“{t.name}”？") == QMessageBox.Yes:
            self.ctx.scheduler.remove(t.id)
            self.editing = None
            self._clear_param_form()
            self.action_list.clear()
            self.refresh_list()
