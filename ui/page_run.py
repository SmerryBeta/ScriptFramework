"""运行控制页：启动/暂停、紧凑状态条（与日志台可拖拽分配高度）、实时日志。"""
import base64
from datetime import timedelta

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QGroupBox,
                               QHBoxLayout, QLabel, QPushButton, QSplitter,
                               QTextEdit, QVBoxLayout, QWidget)

from ui.theme import LOG_COLORS

MAX_LOG_BLOCKS = 2500


class RunPage(QWidget):
    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self._build_ui()
        ctx.bus.sig_log.connect(self._append_log)
        ctx.bus.sig_running.connect(self._on_running)
        ctx.bus.sig_status.connect(self._on_status)
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._tick_elapsed)
        self._timer.start()
        self._on_running(self.ctx.state.running)

    # ---------- UI ----------
    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(8)

        # 控制条
        bar = QHBoxLayout()
        self.btn_toggle = QPushButton("▶  启动脚本 (F8)")
        self.btn_toggle.setObjectName("bigSuccess")
        self.btn_toggle.clicked.connect(self._toggle)
        self.btn_stop = QPushButton("■  停止")
        self.btn_stop.setObjectName("danger")
        self.btn_stop.clicked.connect(lambda: self.ctx.runner.stop(source="ui"))
        bar.addWidget(self.btn_toggle)
        bar.addWidget(self.btn_stop)
        bar.addSpacing(18)

        bar.addWidget(QLabel("main 脚本"))
        self.combo_main = QComboBox()
        self.combo_main.setMinimumWidth(200)
        self.combo_main.currentTextChanged.connect(self._change_main)
        bar.addWidget(self.combo_main)

        self.chk_beep = QCheckBox("提示音")
        self.chk_beep.toggled.connect(self._change_beep)
        bar.addWidget(self.chk_beep)

        self.chk_afk = QCheckBox("防挂机点击")
        self.chk_afk.toggled.connect(self._save_afk)
        self.spin_afk = QDoubleSpinBox()
        self.spin_afk.setRange(0, 3600)
        self.spin_afk.setDecimals(1)
        self.spin_afk.setSuffix(" s")
        self.spin_afk.valueChanged.connect(self._save_afk)
        bar.addWidget(self.chk_afk)
        bar.addWidget(self.spin_afk)
        bar.addStretch()
        root.addLayout(bar)

        # 状态条 + 日志（可拖拽分配高度）
        self.splitter = QSplitter(Qt.Vertical)
        self.splitter.setChildrenCollapsible(False)
        root.addWidget(self.splitter, 1)

        # ---- 紧凑状态条 ----
        strip = QWidget()
        strip.setObjectName("statusStrip")
        strip.setMinimumHeight(54)
        sl = QHBoxLayout(strip)
        sl.setContentsMargins(12, 6, 12, 6)
        sl.setSpacing(20)

        self.lbl_state = self._cell(sl, "状态")
        self.lbl_event = self._cell(sl, "当前事件")
        self.lbl_line = self._cell(sl, "当前行", stretch=1)
        self.lbl_click = self._cell(sl, "点击")
        self.lbl_rounds = self._cell(sl, "轮次")
        self.lbl_elapsed = self._cell(sl, "时长")
        self.splitter.addWidget(strip)

        # ---- 日志台 ----
        log_box = QGroupBox("日志")
        lv = QVBoxLayout(log_box)
        tools = QHBoxLayout()
        self.chk_autoscroll = QCheckBox("自动滚动")
        self.chk_autoscroll.setChecked(True)
        btn_clear = QPushButton("清空")
        btn_clear.clicked.connect(lambda: self.console.clear())
        btn_dump = QPushButton("导出…")
        btn_dump.clicked.connect(self._dump_log)
        tools.addWidget(self.chk_autoscroll)
        tools.addStretch()
        tools.addWidget(btn_clear)
        tools.addWidget(btn_dump)
        lv.addLayout(tools)
        self.console = QTextEdit()
        self.console.setObjectName("logConsole")
        self.console.setReadOnly(True)
        self.console.setLineWrapMode(QTextEdit.NoWrap)
        self.console.setMinimumHeight(140)
        lv.addWidget(self.console)
        self.splitter.addWidget(log_box)

        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setSizes([70, 520])

        # 记住分割位置
        saved = self.ctx.config.get("run_splitter")
        if saved:
            try:
                self.splitter.restoreState(base64.b64decode(saved))
            except Exception:
                pass
        self._split_save = QTimer(self)
        self._split_save.setSingleShot(True)
        self._split_save.setInterval(400)
        self._split_save.timeout.connect(
            lambda: self.ctx.config.set("run_splitter",
                                        base64.b64encode(self.splitter.saveState().data()).decode()))
        self.splitter.splitterMoved.connect(lambda *_: self._split_save.start())

    def _cell(self, lay: QHBoxLayout, caption: str, stretch: int = 0) -> QLabel:
        """状态条里的一个格子：上小标题、下数值。返回数值 QLabel。"""
        box = QWidget()
        v = QVBoxLayout(box)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(1)
        cap = QLabel(caption)
        cap.setObjectName("cellCaption")
        val = QLabel("—")
        val.setObjectName("cellValue")
        v.addWidget(cap)
        v.addWidget(val)
        lay.addWidget(box, stretch)
        return val

    # ---------- 槽 ----------
    def _toggle(self):
        runner = self.ctx.runner
        if runner.running:
            runner.stop(source="ui")
        else:
            project = self.ctx.current_project()
            if project is None:
                self.ctx.logger.error("没有可用项目，请先在设置页创建")
                return
            runner.start(project)

    def _on_running(self, running: bool):
        if running:
            self.btn_toggle.setText("⏸  暂停脚本 (F8)")
            self._set_toggle_style("bigDanger")
            self.lbl_state.setText("运行中")
            self.lbl_state.setStyleSheet("color:#3fb950;")
        else:
            self.btn_toggle.setText("▶  启动脚本 (F8)")
            self._set_toggle_style("bigSuccess")
            self.lbl_state.setText("已停止")
            self.lbl_state.setStyleSheet("color:#dfe1e5;")
            self.lbl_event.setText("—")
            self.lbl_line.setText("—")
        self._tick_elapsed()

    def _set_toggle_style(self, name: str):
        self.btn_toggle.setObjectName(name)
        self.btn_toggle.style().unpolish(self.btn_toggle)
        self.btn_toggle.style().polish(self.btn_toggle)

    def _on_status(self, payload: dict):
        if self.ctx.state.running:
            self.lbl_state.setText("运行中")
            self.lbl_state.setStyleSheet("color:#3fb950;")
        self._elide_label(self.lbl_event, payload.get("event") or "—")
        self._elide_label(self.lbl_line, payload.get("line") or "—")
        self.lbl_click.setText(str(payload.get("click_count", 0)))
        self.lbl_rounds.setText(str(payload.get("rounds", 0)))

    @staticmethod
    def _elide_label(lbl: QLabel, text: str):
        """长文字中间省略，悬停可看全文（避免溢出被截掉看不见）。"""
        fm = lbl.fontMetrics()
        width = max(60, lbl.width() - 6)
        lbl.setText(fm.elidedText(text, Qt.ElideMiddle, width))
        lbl.setToolTip(text)

    def _tick_elapsed(self):
        sec = int(self.ctx.state.elapsed()) if self.ctx.state.running else 0
        txt = str(timedelta(seconds=sec)) if sec >= 3600 else \
            f"{sec // 60:02d}:{sec % 60:02d}"
        self.lbl_elapsed.setText(txt)
        self.lbl_click.setText(str(self.ctx.state.click_count))
        self.lbl_rounds.setText(str(self.ctx.state.rounds))

    def _append_log(self, level: str, msg: str, ts: str):
        color = LOG_COLORS.get(level, "#dfe1e5")
        safe = (msg.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))
        self.console.append(f'<span style="color:#8b8f96">{ts}</span> '
                            f'<span style="color:{color}">{safe}</span>')
        doc = self.console.document()
        if doc.blockCount() > MAX_LOG_BLOCKS:
            cursor = QTextCursor(doc)
            cursor.movePosition(QTextCursor.Start)
            cursor.movePosition(QTextCursor.NextBlock, QTextCursor.KeepAnchor,
                                doc.blockCount() - MAX_LOG_BLOCKS)
            cursor.removeSelectedText()
        if self.chk_autoscroll.isChecked():
            sb = self.console.verticalScrollBar()
            sb.setValue(sb.maximum())

    def _dump_log(self):
        from PySide6.QtWidgets import QFileDialog
        path, _ = QFileDialog.getSaveFileName(self, "导出日志", "log_export.txt",
                                              "Text (*.txt)")
        if path:
            with open(path, "w", encoding="utf-8") as f:
                f.write(self.console.toPlainText())

    # ---------- 项目作用域 ----------
    def _change_main(self, event_name: str):
        project = self.ctx.current_project()
        if project is None or not event_name:
            return
        rel = f"event/{event_name}.txt"
        if project.data.get("main") != rel:
            project.data["main"] = rel
            project.save()
            self.ctx.logger.info(f"main 脚本已切换为 {rel}（运行中则下一轮生效）")

    def _change_beep(self, on: bool):
        project = self.ctx.current_project()
        if project:
            project.data["beep"] = on
            project.save()

    def _save_afk(self, *_):
        project = self.ctx.current_project()
        if project is None:
            return
        interval = self.spin_afk.value() if self.chk_afk.isChecked() else 0
        project.data["anti_afk_interval"] = interval
        project.save()

    def on_project_changed(self):
        project = self.ctx.current_project()
        if project is None:
            return
        # main 下拉（不触发保存：blockSignals）
        self.combo_main.blockSignals(True)
        self.combo_main.clear()
        self.combo_main.addItems(project.list_events())
        current = project.data.get("main", "event/main.txt").split("/")[-1].removesuffix(".txt")
        if current in project.list_events():
            self.combo_main.setCurrentText(current)
        self.combo_main.blockSignals(False)

        self.chk_beep.blockSignals(True)
        self.chk_beep.setChecked(bool(project.data.get("beep", True)))
        self.chk_beep.blockSignals(False)

        interval = float(project.data.get("anti_afk_interval", 0))
        self.chk_afk.blockSignals(True)
        self.spin_afk.blockSignals(True)
        self.chk_afk.setChecked(interval > 0)
        self.spin_afk.setValue(interval if interval > 0 else 5)
        self.chk_afk.blockSignals(False)
        self.spin_afk.blockSignals(False)
