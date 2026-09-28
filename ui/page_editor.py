"""脚本编辑器页：event DSL 高亮编辑、图片名补全、静态检查。"""
import os
import re

from PySide6.QtCore import QRegularExpression, Qt, Signal
from PySide6.QtGui import (QColor, QFont, QSyntaxHighlighter, QTextCharFormat,
                           QTextCursor)
from PySide6.QtWidgets import (QComboBox, QFormLayout, QHBoxLayout,
                               QInputDialog, QLabel, QListWidget,
                               QListWidgetItem, QPlainTextEdit, QPushButton,
                               QSpinBox, QSplitter, QVBoxLayout, QWidget)

from core.analysis import IMAGE_TOKEN, check_script

ATOMS = ["$sleep-", "$print ", "$l_p-", "$l_r-", "$r_p-", "$r_r-",
         "$scroll-", "$write-", "$k_p-", "$k_r-"]

HIGHLIGHT_RULES = [
    (r"#[^\n]*", "#6a737d", False, True),                        # 注释
    (r"\$[a-z_]+", "#d2a8ff", True, False),                      # 原子操作
    (r"\{.*?\}", "#e3b341", True, False),                        # 子事件触发
    (r"[\w./\\\-]+\.(?:png|jpg|jpeg)", "#7ee787", False, False),  # 素材路径
    (r"-(?:\d+(?:\.\d+)?)\s*$", "#ffa657", False, False),        # 超时秒数
    (r"^[A-Za-z]+(?=-)", "#79c0ff", True, False),                # 按键名
]


class DslHighlighter(QSyntaxHighlighter):
    def __init__(self, doc):
        super().__init__(doc)
        self.rules = []
        for pattern, color, bold, italic in HIGHLIGHT_RULES:
            fmt = QTextCharFormat()
            fmt.setForeground(QColor(color))
            if bold:
                fmt.setFontWeight(QFont.Bold)
            if italic:
                fmt.setFontItalic(True)
            self.rules.append((QRegularExpression(pattern), fmt))

    def highlightBlock(self, text: str):
        for regex, fmt in self.rules:
            it = regex.globalMatch(text)
            while it.hasNext():
                m = it.next()
                self.setFormat(m.capturedStart(), m.capturedLength(), fmt)


class EditorPage(QWidget):
    saved = Signal(str)          # 保存了某事件脚本（文件名）→ 通知素材页刷新引用

    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self.current_event = ""
        self._build_ui()

    # ---------- UI ----------
    def _build_ui(self):
        # 补全弹窗先建（installEventFilter 后可能有事件立即进来）
        self._popup = QListWidget()
        self._popup.setWindowFlags(Qt.ToolTip | Qt.FramelessWindowHint)
        self._popup.setFocusPolicy(Qt.NoFocus)
        self._popup.itemClicked.connect(lambda _: self._accept_completion())
        self._completing = False

        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        split = QSplitter(Qt.Horizontal)
        root.addWidget(split)

        # 左：文件列表
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.addWidget(QLabel("事件脚本"))
        self.file_list = QListWidget()
        self.file_list.currentTextChanged.connect(self._on_file_selected)
        lv.addWidget(self.file_list, 1)
        row = QHBoxLayout()
        for text, fn in (("新建", self._new_file), ("复制", self._copy_file),
                         ("重命名", self._rename_file), ("删除", self._delete_file)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
        lv.addLayout(row)
        split.addWidget(left)

        # 右：编辑器 + 检查面板
        right = QSplitter(Qt.Vertical)
        editor_box = QWidget()
        ev = QVBoxLayout(editor_box)
        ev.setContentsMargins(0, 0, 0, 0)
        top = QHBoxLayout()
        self.lbl_file = QLabel("未打开文件")
        self.lbl_file.setObjectName("muted")
        self.btn_save = QPushButton("保存 (Ctrl+S)")
        self.btn_save.clicked.connect(self.save)
        self.btn_insert = QPushButton("插入图片行…")
        self.btn_insert.clicked.connect(self._insert_line_dialog)
        top.addWidget(self.lbl_file, 1)
        top.addWidget(self.btn_insert)
        top.addWidget(self.btn_save)
        ev.addLayout(top)

        self.editor = QPlainTextEdit()
        self.editor.setTabStopDistance(4 * self.editor.fontMetrics().horizontalAdvance(" "))
        self.highlighter = DslHighlighter(self.editor.document())
        self.editor.textChanged.connect(self._on_text_changed)
        self.editor.installEventFilter(self)
        ev.addWidget(self.editor)
        right.addWidget(editor_box)

        # 检查面板
        issue_box = QWidget()
        iv = QVBoxLayout(issue_box)
        iv.setContentsMargins(0, 4, 0, 0)
        ihead = QHBoxLayout()
        self.lbl_issues = QLabel("检查：—")
        btn_check = QPushButton("重新检查")
        btn_check.clicked.connect(self.run_check)
        ihead.addWidget(self.lbl_issues)
        ihead.addStretch()
        ihead.addWidget(btn_check)
        iv.addLayout(ihead)
        self.issue_list = QListWidget()
        self.issue_list.setMaximumHeight(150)
        self.issue_list.setWordWrap(True)
        self.issue_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.issue_list.itemDoubleClicked.connect(self._goto_issue)
        iv.addWidget(self.issue_list)
        right.addWidget(issue_box)
        right.setStretchFactor(0, 5)
        right.setStretchFactor(1, 1)
        split.addWidget(right)
        split.setStretchFactor(0, 1)
        split.setStretchFactor(1, 4)

    # ---------- 文件列表 ----------
    def reload_files(self, select: str = ""):
        project = self.ctx.current_project()
        self.file_list.blockSignals(True)
        self.file_list.clear()
        if project:
            self.file_list.addItems(project.list_events())
        self.file_list.blockSignals(False)
        if select and select in (project.list_events() if project else []):
            self.file_list.setCurrentText(select)
        elif self.file_list.count() > 0:
            self.file_list.setCurrentRow(0)

    def _on_file_selected(self, name: str):
        if not name:
            return
        self.load_event(name)

    def load_event(self, name: str, line: int = 0):
        if self.editor.document().isModified():
            self.save()
        project = self.ctx.current_project()
        if project is None:
            return
        self.current_event = name
        try:
            text = project.event_path(name).read_text(encoding="utf-8")
        except OSError:
            text = ""
        self.editor.setPlainText(text)
        self.editor.document().setModified(False)
        self.lbl_file.setText(f"{name}.txt")
        if line > 0:
            self._goto_line(line)
        self.run_check()

    def open_event(self, name: str, line: int = 0):
        """供素材页/其它页面跳转打开。"""
        self.reload_files(select=name)
        self.load_event(name, line)

    # ---------- 保存与检查 ----------
    def save(self):
        project = self.ctx.current_project()
        if project is None or not self.current_event:
            return
        path = project.event_path(self.current_event)
        path.write_text(self.editor.toPlainText(), encoding="utf-8")
        self.editor.document().setModified(False)
        self.ctx.logger.info(f"已保存 {path.name}")
        self.run_check()
        self.saved.emit(self.current_event)

    def run_check(self):
        project = self.ctx.current_project()
        self.issue_list.clear()
        if project is None or not self.current_event:
            self.lbl_issues.setText("检查：—")
            return
        issues = check_script(project, self.current_event)
        errors = sum(1 for i in issues if i.severity == "error")
        warns = len(issues) - errors
        self.lbl_issues.setText(f"检查：错误 {errors} · 警告 {warns}"
                                + ("  ✔ 脚本无问题" if not issues else ""))
        for i in issues:
            item = QListWidgetItem(f"行 {i.line_no} · {i.message}")
            item.setForeground(QColor("#f85149" if i.severity == "error" else "#d29922"))
            item.setData(Qt.UserRole, i.line_no)
            self.issue_list.addItem(item)

    def _goto_issue(self, item):
        self._goto_line(item.data(Qt.UserRole))

    def _goto_line(self, line_no: int):
        doc = self.editor.document()
        block = doc.findBlockByNumber(max(0, line_no - 1))
        cursor = QTextCursor(block)
        cursor.select(QTextCursor.LineUnderCursor)
        self.editor.setTextCursor(cursor)
        self.editor.setFocus()

    # ---------- 文件操作 ----------
    def _ask_name(self, title: str, default: str = "") -> str:
        name, ok = QInputDialog.getText(self, title, "脚本名（不用带 .txt）", text=default)
        if not ok:
            return ""
        name = name.strip().removesuffix(".txt")
        if not re.fullmatch(r"[\w\u4e00-\u9fff\-]+", name):
            self.ctx.logger.warn("脚本名只能包含中文/字母/数字/下划线/连字符")
            return ""
        return name

    def _new_file(self):
        project = self.ctx.current_project()
        name = self._ask_name("新建事件脚本")
        if not name or project is None:
            return
        if project.event_path(name).exists():
            self.ctx.logger.warn(f"脚本已存在：{name}")
            return
        project.event_path(name).write_text(
            f"# {name}\n# 行格式：Left-target_image/xxx.png  或  {{子事件}}-target_image/xxx.png-超时秒\n",
            encoding="utf-8")
        self.reload_files(select=name)

    def _copy_file(self):
        project = self.ctx.current_project()
        if project is None or not self.current_event:
            return
        name = self._ask_name("复制为…", default=self.current_event + "_copy")
        if not name:
            return
        src = project.event_path(self.current_event)
        project.event_path(name).write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
        self.reload_files(select=name)

    def _rename_file(self):
        from PySide6.QtWidgets import QMessageBox
        project = self.ctx.current_project()
        if project is None or not self.current_event:
            return
        old = self.current_event
        name = self._ask_name("重命名", default=old)
        if not name or name == old:
            return
        # 同步更新其它脚本里的 {old} 引用
        refs = []
        for ev in project.list_events():
            if ev == old:
                continue
            text = project.event_path(ev).read_text(encoding="utf-8")
            if "{" + old + "}" in text:
                refs.append(ev)
        msg = f"重命名 {old} → {name}"
        if refs:
            msg += f"\n将同步更新 {len(refs)} 个脚本中的 {{旧名}} 引用：{'、'.join(refs)}"
        if QMessageBox.question(self, "重命名", msg) != QMessageBox.Yes:
            return
        for ev in refs:
            p = project.event_path(ev)
            p.write_text(p.read_text(encoding="utf-8").replace("{" + old + "}", "{" + name + "}"),
                         encoding="utf-8")
        os.replace(project.event_path(old), project.event_path(name))
        if project.data.get("main", "").endswith(old + ".txt"):
            project.data["main"] = f"event/{name}.txt"
            project.save()
        self.reload_files(select=name)

    def _delete_file(self):
        from PySide6.QtWidgets import QMessageBox
        project = self.ctx.current_project()
        if project is None or not self.current_event:
            return
        name = self.current_event
        # 统计引用
        ref_count = 0
        for ev in project.list_events():
            if ev != name and "{" + name + "}" in project.event_path(ev).read_text(encoding="utf-8"):
                ref_count += 1
        warn = f"确定删除 {name}.txt ？"
        if ref_count:
            warn += f"\n注意：仍有 {ref_count} 个脚本引用 {{name}} 事件，删除后相关行将失效！"
        if project.data.get("main", "").endswith(name + ".txt"):
            warn += "\n这是 main 脚本，删除后自动化将无法启动！"
        if QMessageBox.question(self, "删除", warn) != QMessageBox.Yes:
            return
        project.event_path(name).unlink(missing_ok=True)
        self.current_event = ""
        self.editor.setPlainText("")
        self.lbl_file.setText("未打开文件")
        self.reload_files()

    # ---------- 编辑器事件 / 补全 ----------
    def _on_text_changed(self):
        if self.current_event:
            modified = self.editor.document().isModified()
            self.lbl_file.setText(f"{self.current_event}.txt" + ("  ●" if modified else ""))
        try:
            self._maybe_complete()
        except Exception:
            self._popup.hide()

    def eventFilter(self, obj, event):
        from PySide6.QtCore import QEvent
        if obj is self.editor and self._popup.isVisible():
            if event.type() == QEvent.KeyPress:
                key = event.key()
                if key in (Qt.Key_Tab, Qt.Key_Return, Qt.Key_Enter):
                    self._accept_completion()
                    return True
                if key == Qt.Key_Up:
                    self._move_popup(-1)
                    return True
                if key == Qt.Key_Down:
                    self._move_popup(1)
                    return True
                if key == Qt.Key_Escape:
                    self._popup.hide()
                    return True
        return super().eventFilter(obj, event)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_S and e.modifiers() & Qt.ControlModifier:
            self.save()
        else:
            super().keyPressEvent(e)

    def _current_word(self) -> str:
        cursor = self.editor.textCursor()
        text = cursor.block().text()[:cursor.positionInBlock()]
        m = re.search(r"[\w.$-]*[\w.$]$", text)
        return m.group(0) if m else ""

    def _maybe_complete(self):
        project = self.ctx.current_project()
        if project is None:
            return
        word = self._current_word()
        if len(word) < 1:
            self._popup.hide()
            return
        candidates = []
        if word.startswith("$"):
            candidates = [a for a in ATOMS if a.startswith(word)]
        else:
            w = word.split("/")[-1]
            candidates = [img for img in project.list_images() if img.startswith(w)]
            # 子事件名补全：{xxx 场景
            if "{" in word or word.startswith("{"):
                name_part = word.split("{")[-1]
                candidates += ["{" + ev + "}" for ev in project.list_events()
                               if ev.startswith(name_part)]
        if not candidates or len(word) < 1:
            self._popup.hide()
            return
        if len(candidates) == 1 and candidates[0] == word:
            self._popup.hide()
            return
        self._popup.clear()
        self._popup.addItems(candidates[:12])
        self._popup.setCurrentRow(0)
        # 弹窗定位到光标下方
        rect = self.editor.cursorRect()
        pos = self.editor.mapToGlobal(rect.bottomLeft())
        self._popup.move(pos)
        self._popup.resize(260, min(len(candidates[:12]), 8) * 26 + 8)
        self._popup.show()
        self._popup.raise_()

    def _move_popup(self, delta: int):
        row = self._popup.currentRow() + delta
        row = max(0, min(row, self._popup.count() - 1))
        self._popup.setCurrentRow(row)

    def _accept_completion(self):
        item = self._popup.currentItem()
        self._popup.hide()
        if item is None:
            return
        candidate = item.text()
        word = self._current_word()
        cursor = self.editor.textCursor()
        if candidate.startswith("$"):
            insert = candidate[len(word):] if candidate.startswith(word) else candidate
            cursor.insertText(insert)
        elif candidate.startswith("{"):
            # 替换已输入的 “{名字” 片段为完整的 “{名字}”
            m = re.search(r"\{[\w\u4e00-\u9fff-]*$", word)
            if m:
                cursor.movePosition(QTextCursor.Left, QTextCursor.KeepAnchor,
                                    len(m.group(0)))
                cursor.insertText(candidate)
            else:
                cursor.insertText(candidate)
        else:
            tail = word.split("/")[-1]
            insert = candidate[len(tail):] if candidate.startswith(tail) else candidate
            cursor.insertText(insert)
        self.editor.setTextCursor(cursor)

    # ---------- 插入行对话框 ----------
    def _insert_line_dialog(self):
        project = self.ctx.current_project()
        if project is None:
            return
        from PySide6.QtWidgets import QDialog, QDialogButtonBox
        dlg = QDialog(self)
        dlg.setWindowTitle("插入图片行")
        form = QFormLayout(dlg)
        combo_key = QComboBox()
        combo_key.setEditable(True)
        combo_key.addItems(["Left", "Right", "Space", "Esc", "Enter", "F8", "Tab", "left", "right"])
        combo_img = QComboBox()
        combo_img.addItems(project.list_images())
        combo_evt = QComboBox()
        combo_evt.addItem("（无：按键/点击）")
        combo_evt.addItems(project.list_events())
        spin_timeout = QSpinBox()
        spin_timeout.setRange(0, 3600)
        spin_timeout.setValue(0)
        spin_timeout.setSpecialValueText("无限等待")
        form.addRow("按键", combo_key)
        form.addRow("素材图", combo_img)
        form.addRow("或触发子事件", combo_evt)
        form.addRow("超时秒数", spin_timeout)
        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btns.accepted.connect(dlg.accept)
        btns.rejected.connect(dlg.reject)
        form.addRow(btns)
        if dlg.exec() != QDialog.Accepted:
            return
        img = combo_img.currentText()
        evt = combo_evt.currentText()
        timeout = spin_timeout.value()
        if evt != "（无：按键/点击）":
            line = f"{{{evt}}}-target_image/{img}"
        else:
            line = f"{combo_key.currentText()}-target_image/{img}"
        if timeout > 0:
            line += f"-{timeout}"
        cursor = self.editor.textCursor()
        cursor.movePosition(QTextCursor.EndOfLine)
        cursor.insertText(("\n" if cursor.block().text().strip() else "") + line)
        self.editor.setTextCursor(cursor)

    # ---------- 右键图片预览 ----------
    def contextMenuEvent(self, e):
        from PySide6.QtWidgets import QMenu
        cursor = self.editor.cursorForPosition(e.pos())
        text = cursor.block().text()
        # 找光标附近是否有图片 token
        col = cursor.positionInBlock()
        for m in IMAGE_TOKEN.finditer(text):
            if m.start() <= col <= m.end():
                menu = QMenu(self)
                act = menu.addAction(f"预览 {os.path.basename(m.group(1))}")
                if menu.exec(e.globalPos()) == act:
                    self._preview_image(os.path.basename(m.group(1)))
                return
        super().contextMenuEvent(e)

    def _preview_image(self, name: str):
        from PySide6.QtGui import QPixmap
        from PySide6.QtWidgets import QDialog, QLabel
        project = self.ctx.current_project()
        path = project.image_path(name) if project else None
        if path is None or not path.exists():
            self.ctx.logger.warn(f"图片不存在：{name}")
            return
        dlg = QDialog(self)
        dlg.setWindowTitle(name)
        lay = QVBoxLayout(dlg)
        lbl = QLabel()
        pm = QPixmap(str(path))
        lbl.setPixmap(pm.scaled(640, 400, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        info = QLabel(f"{pm.width()}×{pm.height()} px")
        info.setAlignment(Qt.AlignCenter)
        info.setObjectName("muted")
        lay.addWidget(lbl)
        lay.addWidget(info)
        dlg.exec()

    # ---------- 项目切换 ----------
    def on_project_changed(self):
        self.current_event = ""
        self.editor.setPlainText("")
        self.lbl_file.setText("未打开文件")
        self.issue_list.clear()
        self.reload_files()

    # 文本变化时触发补全（挂在 editor 的 textChanged）
    # 注：__init__ 中已连接 _on_text_changed，补全在其中的安全包装里调用
