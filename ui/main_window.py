"""主窗口：侧栏导航 + 项目切换 + 系统托盘。"""
from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (QApplication, QButtonGroup, QComboBox,
                               QHBoxLayout, QLabel, QMainWindow, QMenu,
                               QPushButton, QStackedWidget, QSystemTrayIcon,
                               QVBoxLayout, QWidget)

from ui.page_assets import AssetsPage
from ui.page_box import BoxPage
from ui.page_editor import EditorPage
from ui.page_run import RunPage
from ui.page_scheduler import SchedulerPage
from ui.page_settings import SettingsPage

NAV = [
    ("run", "▶  运行控制", RunPage),
    ("editor", "✎  脚本编辑", EditorPage),
    ("assets", "🖼  素材管理", AssetsPage),
    ("scheduler", "⏰  定时任务", SchedulerPage),
    ("box", "📦  箱子识别", BoxPage),
    ("settings", "⚙  设  置", SettingsPage),
]


def make_icon(running: bool) -> QIcon:
    pm = QPixmap(64, 64)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor("#3fb950" if running else "#6e7681"))
    p.setPen(Qt.NoPen)
    p.drawEllipse(8, 8, 48, 48)
    p.setPen(QColor("white"))
    f = p.font()
    f.setBold(True)
    f.setPointSize(24)
    p.setFont(f)
    p.drawText(pm.rect(), Qt.AlignCenter, "S")
    p.end()
    return QIcon(pm)


class MainWindow(QMainWindow):
    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self.setWindowTitle("SCRIPT_FRAMEWORK — 图像自动化框架")
        self.resize(1180, 760)
        self.setMinimumSize(880, 520)
        self._restore_geometry()
        self._tray_tipped = False

        central = QWidget()
        self.setCentralWidget(central)
        lay = QVBoxLayout(central)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        body = QWidget()
        lay.addWidget(body)
        h = QHBoxLayout(body)   # 侧栏在左、页面在右（此前误用 QVBoxLayout 把侧栏排到了顶部）
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)

        # ---------- 侧栏 ----------
        side = QWidget()
        side.setObjectName("sidebar")
        side.setFixedWidth(190)
        sv = QVBoxLayout(side)
        sv.setContentsMargins(12, 14, 12, 12)
        sv.setSpacing(8)
        title = QLabel("SF 框架")
        title.setObjectName("appTitle")
        sv.addWidget(title)
        sub = QLabel("图像自动化 · 多项目")
        sub.setObjectName("muted")
        sv.addWidget(sub)
        sv.addSpacing(6)

        self.combo_project = QComboBox()
        self.reload_projects()
        self.combo_project.currentTextChanged.connect(self._switch_project)
        sv.addWidget(self.combo_project)
        sv.addSpacing(8)

        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        self.pages: dict[str, QWidget] = {}
        self.stack = QStackedWidget()
        for key, label, cls in NAV:
            btn = QPushButton(label)
            btn.setObjectName("navButton")
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            self.nav_group.addButton(btn)
            page = cls(ctx)
            self.pages[key] = page
            self.stack.addWidget(page)
            btn.clicked.connect(lambda _c=False, k=key: self._nav(k))
            sv.addWidget(btn)
            if key == "run":
                btn.setChecked(True)
        sv.addStretch()
        self.status_dot = QLabel("● 已停止")
        self.status_dot.setObjectName("statusDot")
        sv.addWidget(self.status_dot)

        h.addWidget(side)
        h.addWidget(self.stack, 1)

        # ---------- 页面联动 ----------
        editor: EditorPage = self.pages["editor"]
        assets: AssetsPage = self.pages["assets"]
        assets.open_event_fn = lambda name, line: self._open_editor_at(name, line)
        editor.saved.connect(lambda _name: assets.reload())
        ctx.bus.sig_running.connect(self._on_running)

        # ---------- 托盘 ----------
        self.tray = QSystemTrayIcon(make_icon(False), self)
        m = QMenu()
        self.tray.setContextMenu(m)
        act_show = QAction("打开主窗口", self.tray)
        act_show.triggered.connect(self._show_window)
        self.act_toggle = QAction("启动 / 暂停脚本 (F8)", self.tray)
        self.act_toggle.triggered.connect(self._toggle_script)
        act_quit = QAction("退出", self.tray)
        act_quit.triggered.connect(self._real_quit)
        m.addAction(act_show)
        m.addSeparator()
        m.addAction(self.act_toggle)
        m.addSeparator()
        m.addAction(act_quit)
        self.tray.activated.connect(
            lambda reason: self._show_window() if reason == QSystemTrayIcon.DoubleClick else None)
        self.tray.show()

        self._apply_project_to_pages()
        self._apply_dark_titlebar()
        # 应用退出阶段 Qt 会对窗口补发 close 事件——此时绝不能再弹询问框
        QApplication.instance().aboutToQuit.connect(self._on_app_quitting)

    def _on_app_quitting(self):
        self._quitting = True

    def _apply_dark_titlebar(self):
        """让 Windows 原生标题栏跟随深色主题（DWM 沉浸式深色，同 VS Code/ZCode）。

        Win11 用属性 20（DWMWA_USE_IMMERSIVE_DARK_MODE），旧 Win10 1809 用 19。
        失败则保持原生外观，不影响功能。
        """
        try:
            import ctypes
            hwnd = int(self.winId())
            value = ctypes.c_int(1)
            for attr in (20, 19):
                if ctypes.windll.dwmapi.DwmSetWindowAttribute(
                        hwnd, attr, ctypes.byref(value), ctypes.sizeof(value)) == 0:
                    break
        except Exception:
            pass

    # ---------- 导航 ----------
    def _nav(self, key: str):
        self.stack.setCurrentWidget(self.pages[key])
        page = self.pages[key]
        on_show = getattr(page, "on_show", None)
        if on_show:
            on_show()

    def _open_editor_at(self, name: str, line: int):
        self._nav("editor")
        self.pages["editor"].open_event(name, line)

    # ---------- 项目 ----------
    def reload_projects(self):
        self.combo_project.blockSignals(True)
        self.combo_project.clear()
        for p in self.ctx.projects.list_projects():
            self.combo_project.addItem(p.name, p.id)
        cur = self.ctx.current_project()
        if cur:
            self.combo_project.setCurrentText(cur.name)
        self.combo_project.blockSignals(False)

    def _switch_project(self, _name: str):
        pid = self.combo_project.currentData()
        if not pid:
            return
        if self.ctx.runner.running:
            from PySide6.QtWidgets import QMessageBox
            if QMessageBox.question(
                    self, "切换项目", "脚本正在运行，切换项目会先停止脚本，继续？") != QMessageBox.Yes:
                self.reload_projects()
                return
            self.ctx.runner.stop(source="ui")
        self.ctx.switch_project(pid)
        self._apply_project_to_pages()

    def _apply_project_to_pages(self):
        for page in self.pages.values():
            fn = getattr(page, "on_project_changed", None)
            if fn:
                fn()

    # ---------- 状态 ----------
    def _on_running(self, running: bool):
        self.status_dot.setText("● 运行中" if running else "● 已停止")
        self.status_dot.setStyleSheet("color:#3fb950;font-weight:600;" if running
                                      else "color:#8b8f96;")
        self.tray.setIcon(make_icon(running))

    def _toggle_script(self):
        run: RunPage = self.pages["run"]
        run._toggle()

    # ---------- 窗口/托盘 ----------
    def _show_window(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _real_quit(self):
        self._save_geometry()
        self._quitting = True
        QApplication.quit()

    def _restore_geometry(self):
        """记住窗口大小/位置——小屏调一次，以后每次照旧。"""
        import base64
        geo = self.ctx.config.get("window_geometry")
        if geo:
            try:
                from PySide6.QtCore import QByteArray
                self.restoreGeometry(QByteArray(base64.b64decode(geo)))
            except Exception:
                pass

    def _save_geometry(self):
        import base64
        self.ctx.config.set("window_geometry",
                            base64.b64encode(self.saveGeometry().data()).decode())

    def _has_active_work(self) -> bool:
        """脚本在跑或定时任务待触发——此时退出会中断挂机计划。"""
        if self.ctx.state.running:
            return True
        try:
            return any(t.enabled for t in self.ctx.scheduler.tasks)
        except Exception:
            return False

    def _cleanup_and_quit(self):
        try:
            self.ctx.runner.stop(source="exit")
            self.ctx.scheduler.shutdown()
        except Exception:
            pass

    def _minimize_to_tray(self):
        self.hide()
        if not self._tray_tipped:
            self._tray_tipped = True
            self.tray.showMessage("SCRIPT_FRAMEWORK",
                                  "已最小化到托盘，脚本与定时任务继续运行。\n双击托盘图标恢复窗口；托盘右键可退出。",
                                  QSystemTrayIcon.Information, 4000)

    def closeEvent(self, e):
        self._save_geometry()
        # 正在退出 / 系统发起（注销关机）/ 窗口已隐藏（托盘中收到补发事件）：
        # 直接放行，不询问——否则模态框会把退出/注销卡死
        if getattr(self, "_quitting", False) or e.spontaneous() or not self.isVisible():
            self._quitting = True
            self._cleanup_and_quit()
            e.accept()
            return

        behavior = str(self.ctx.config.get("close_behavior", "ask"))
        if behavior == "tray":
            self._minimize_to_tray()
            e.ignore()
            return
        if behavior == "exit":
            self._quitting = True
            self._cleanup_and_quit()
            e.accept()
            return

        # ask：每次询问（勾选“下次不再询问”后按所选行为记住）
        from PySide6.QtWidgets import QCheckBox, QMessageBox
        box = QMessageBox(self)
        box.setWindowTitle("关闭 SCRIPT_FRAMEWORK")
        box.setIcon(QMessageBox.Question)
        if self._has_active_work():
            box.setText("脚本或定时任务正在运行，要关闭程序还是最小化到托盘继续挂机？")
        else:
            box.setText("要关闭程序，还是最小化到托盘？")
        box.setInformativeText("最小化到托盘：脚本与定时任务继续运行（挂机过夜推荐）。\n"
                               "关闭程序：停止脚本与全部定时任务后退出。")
        chk = QCheckBox("记住我的选择，下次不再询问（设置页可改回）")
        box.setCheckBox(chk)
        btn_tray = box.addButton("最小化到托盘", QMessageBox.AcceptRole)
        btn_exit = box.addButton("关闭程序", QMessageBox.DestructiveRole)
        box.addButton("取消", QMessageBox.RejectRole)
        box.exec()
        clicked = box.clickedButton()
        if clicked is btn_tray:
            if chk.isChecked():
                self.ctx.config.set("close_behavior", "tray")
            self._minimize_to_tray()
            e.ignore()
        elif clicked is btn_exit:
            if chk.isChecked():
                self.ctx.config.set("close_behavior", "exit")
            self._quitting = True
            self._cleanup_and_quit()
            e.accept()
        else:
            e.ignore()
