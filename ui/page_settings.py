"""设置页：全局设置 + 当前项目设置 + 新建项目。"""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout,
                               QGroupBox, QHBoxLayout, QInputDialog, QLabel,
                               QLineEdit, QMessageBox, QPushButton, QSpinBox,
                               QTabWidget, QVBoxLayout, QWidget)


class SettingsPage(QWidget):
    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self._build_ui()
        self.reload()

    # ---------- UI ----------
    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        tabs = QTabWidget()
        root.addWidget(tabs)

        # 全局
        g = QWidget()
        gv = QVBoxLayout(g)
        box = QGroupBox("应用")
        form = QFormLayout(box)
        self.combo_close = QComboBox()
        self.combo_close.addItem("有任务运行时询问（推荐）", "ask")
        self.combo_close.addItem("总是最小化到托盘（挂机过夜用）", "tray")
        self.combo_close.addItem("总是直接退出", "exit")
        self.edit_hk1 = QLineEdit()
        self.edit_hk1.setReadOnly(True)
        self.edit_hk2 = QLineEdit()
        self.edit_hk2.setReadOnly(True)
        self.edit_boxdir = QLineEdit()
        self.lbl_logdir = QLabel("—")
        self.lbl_logdir.setObjectName("muted")
        form.addRow("关闭按钮 ×", self.combo_close)
        form.addRow("启动/暂停热键", self.edit_hk1)
        form.addRow("停止热键", self.edit_hk2)
        form.addRow("箱子识别日志目录", self.edit_boxdir)
        form.addRow("文本/截图日志目录", self.lbl_logdir)
        gv.addWidget(box)

        pbox = QGroupBox("项目管理")
        pv = QHBoxLayout(pbox)
        self.lbl_projects = QLabel("—")
        btn_new = QPushButton("新建项目…")
        btn_new.setObjectName("primary")
        btn_new.clicked.connect(self._new_project)
        pv.addWidget(self.lbl_projects, 1)
        pv.addWidget(btn_new)
        gv.addWidget(pbox)
        gv.addStretch()

        btn_save_g = QPushButton("保存全局设置")
        btn_save_g.setObjectName("primary")
        btn_save_g.clicked.connect(self._save_global)
        gv.addWidget(btn_save_g)
        tabs.addTab(g, "全局")

        # 项目
        p = QWidget()
        psv = QVBoxLayout(p)
        pbox2 = QGroupBox("通用（core 引擎读取）")
        f1 = QFormLayout(pbox2)
        self.edit_pname = QLineEdit()
        self.combo_main = QComboBox()
        self.spin_delay = QDoubleSpinBox()
        self.spin_delay.setRange(0, 10)
        self.spin_delay.setDecimals(1)
        self.spin_delay.setSuffix(" s")
        self.chk_beep = QCheckBox("命中提示音")
        self.spin_afk = QDoubleSpinBox()
        self.spin_afk.setRange(0, 3600)
        self.spin_afk.setDecimals(1)
        self.spin_afk.setSuffix(" s（0=关闭）")
        self.spin_threshold = QDoubleSpinBox()
        self.spin_threshold.setRange(0.001, 0.1)
        self.spin_threshold.setDecimals(4)
        self.spin_threshold.setSingleStep(0.001)
        self.spin_warn = QSpinBox()
        self.spin_warn.setRange(10, 3600)
        self.spin_warn.setSuffix(" s")
        self.edit_prefixes = QLineEdit()
        self.edit_prefixes.setPlaceholderText("英文逗号分隔，如 continue")
        f1.addRow("项目名称", self.edit_pname)
        f1.addRow("main 脚本", self.combo_main)
        f1.addRow("行间延迟", self.spin_delay)
        f1.addRow("提示音", self.chk_beep)
        f1.addRow("防挂机点击间隔", self.spin_afk)
        f1.addRow("匹配阈值", self.spin_threshold)
        f1.addRow("行等待告警", self.spin_warn)
        f1.addRow("自动截图前缀", self.edit_prefixes)
        psv.addWidget(pbox2)

        ebox = QGroupBox("项目环境（供 bat 脚本 / 定时动作引用，引擎不直接使用）")
        f2 = QFormLayout(ebox)
        self.env_edits: dict[str, QLineEdit] = {}
        for key, label, secret in (
                ("steam_path", "Steam 路径", False),
                ("game_id", "游戏 AppID", False),
                ("window_title", "窗口标题（模糊匹配）", False),
                ("regions", "区服（英文逗号分隔）", False),
                ("ahk_path", "AutoHotkey 路径", False),
                ("lock_password", "锁屏密码", True)):
            edit = QLineEdit()
            if secret:
                edit.setEchoMode(QLineEdit.Password)
            self.env_edits[key] = edit
            f2.addRow(label, edit)
        psv.addWidget(ebox)

        btn_save_p = QPushButton("保存项目设置")
        btn_save_p.setObjectName("primary")
        btn_save_p.clicked.connect(self._save_project)
        psv.addWidget(btn_save_p)
        psv.addStretch()
        tabs.addTab(p, "当前项目")

    # ---------- 数据 ----------
    def reload(self):
        cfg = self.ctx.config
        behavior = str(cfg.get("close_behavior", "ask"))
        if behavior not in ("ask", "tray", "exit"):
            behavior = "ask"
        self.combo_close.setCurrentIndex(max(0, self.combo_close.findData(behavior)))
        self.edit_hk1.setText(str(cfg.get("hotkey_start_stop", "f8")).upper())
        self.edit_hk2.setText(str(cfg.get("hotkey_stop", "f12")).upper())
        self.edit_boxdir.setText(str(cfg.get("box_log_dir", "../log")))
        self.lbl_logdir.setText(str(self.ctx.logger.root))
        self.lbl_projects.setText("已有项目：" + "、".join(self.ctx.projects.list_ids())
                                  + "（切换项目用左侧栏顶部下拉框）")

        project = self.ctx.current_project()
        if project is None:
            return
        self.edit_pname.setText(project.name)
        self.combo_main.blockSignals(True)
        self.combo_main.clear()
        self.combo_main.addItems(project.list_events())
        main_stem = project.data.get("main", "event/main.txt").split("/")[-1].removesuffix(".txt")
        if main_stem in project.list_events():
            self.combo_main.setCurrentText(main_stem)
        self.combo_main.blockSignals(False)
        self.spin_delay.setValue(float(project.data.get("delay", 0)))
        self.chk_beep.setChecked(bool(project.data.get("beep", True)))
        self.spin_afk.setValue(float(project.data.get("anti_afk_interval", 0)))
        self.spin_threshold.setValue(float(project.data.get("match_threshold", 0.006)))
        self.spin_warn.setValue(int(project.data.get("line_timeout_warn", 60)))
        self.edit_prefixes.setText(",".join(project.data.get("screenshot_prefixes", [])))
        for key, edit in self.env_edits.items():
            v = project.data.get("env", {}).get(key, "")
            edit.setText(",".join(v) if isinstance(v, list) else str(v))

    def _save_global(self):
        cfg = self.ctx.config
        cfg.set("close_behavior", self.combo_close.currentData())
        cfg.set("box_log_dir", self.edit_boxdir.text().strip())
        self.ctx.logger.info("全局设置已保存")

    def _save_project(self):
        project = self.ctx.current_project()
        if project is None:
            return
        project.data["name"] = self.edit_pname.text().strip() or project.id
        project.data["main"] = f"event/{self.combo_main.currentText()}.txt"
        project.data["delay"] = self.spin_delay.value()
        project.data["beep"] = self.chk_beep.isChecked()
        project.data["anti_afk_interval"] = self.spin_afk.value()
        project.data["match_threshold"] = self.spin_threshold.value()
        project.data["line_timeout_warn"] = self.spin_warn.value()
        project.data["screenshot_prefixes"] = [
            s.strip() for s in self.edit_prefixes.text().split(",") if s.strip()]
        env = project.data.setdefault("env", {})
        for key, edit in self.env_edits.items():
            env[key] = edit.text().strip()
        env["regions"] = [s.strip() for s in env["regions"].split(",") if s.strip()]
        project.save()
        self.ctx.logger.info(f"项目设置已保存：{project.name}（部分项下次启动脚本生效）")

    def _new_project(self):
        name, ok = QInputDialog.getText(self, "新建项目",
                                        "项目文件夹名（英文，如 genshin_impact）")
        if not ok or not name.strip():
            return
        display, ok2 = QInputDialog.getText(self, "新建项目", "显示名称（可用中文）",
                                            text=name.strip())
        try:
            proj = self.ctx.projects.create(name.strip(),
                                            display.strip() if ok2 and display.strip() else "")
            self.ctx.logger.success(f"项目已创建：{proj.id}（{proj.root}）")
            self.reload()
            QMessageBox.information(self, "新建项目",
                                    f"项目 {proj.id} 已创建。\n接下来可：\n"
                                    f"  1. 在素材管理页截图裁剪添加素材\n"
                                    f"  2. 在脚本编辑器页编写 event 脚本\n"
                                    f"  3. 左侧栏切换到该项目")
        except (ValueError, OSError) as e:
            QMessageBox.warning(self, "新建失败", str(e))

    def on_project_changed(self):
        self.reload()
