"""素材管理页：缩略图网格 + 引用统计 + 替换/裁剪/匹配测试。"""
import shutil

import numpy as np
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QBrush, QColor, QPainter, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QFileDialog,
                               QHBoxLayout, QInputDialog, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMessageBox,
                               QPushButton, QSplitter, QVBoxLayout, QWidget)

from core.analysis import scan_references
from ui.widgets.crop_dialog import CropDialog
from ui.widgets.match_test import MatchTestDialog

THUMB = 112


class AssetsPage(QWidget):
    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self._refs = {}
        self._missing = set()
        self.open_event_fn = None       # 由主窗口注入：open_event(name, line)
        self._build_ui()

    # ---------- UI ----------
    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)

        bar = QHBoxLayout()
        btn_crop = QPushButton("📷 截图裁剪新增")
        btn_crop.clicked.connect(self._crop_new)
        btn_replace = QPushButton("替换…")
        btn_replace.clicked.connect(self._replace_image)
        btn_test = QPushButton("匹配测试")
        btn_test.clicked.connect(self._test_image)
        btn_delete = QPushButton("删除")
        btn_delete.setObjectName("danger")
        btn_delete.clicked.connect(self._delete_image)
        self.edit_filter = QLineEdit()
        self.edit_filter.setPlaceholderText("搜索素材名…")
        self.edit_filter.textChanged.connect(self.reload)
        self.combo_filter = QComboBox()
        self.combo_filter.addItems(["全部", "被引用", "未引用", "缺失素材"])
        self.combo_filter.currentTextChanged.connect(self.reload)
        self.combo_sort = QComboBox()
        self.combo_sort.addItems(["按名称", "按引用次数"])
        self.combo_sort.currentTextChanged.connect(self.reload)
        for w in (btn_crop, btn_replace, btn_test, btn_delete):
            bar.addWidget(w)
        bar.addStretch()
        bar.addWidget(QLabel("筛选"))
        bar.addWidget(self.combo_filter)
        bar.addWidget(QLabel("排序"))
        bar.addWidget(self.combo_sort)
        bar.addWidget(self.edit_filter)
        root.addLayout(bar)

        split = QSplitter(Qt.Horizontal)
        root.addWidget(split, 1)

        self.grid = QListWidget()
        self.grid.setViewMode(QListWidget.IconMode)
        self.grid.setIconSize(QSize(THUMB, THUMB))
        self.grid.setResizeMode(QListWidget.Adjust)
        self.grid.setMovement(QListWidget.Static)
        self.grid.setSpacing(10)
        self.grid.setSelectionMode(QAbstractItemView.SingleSelection)
        self.grid.currentItemChanged.connect(lambda cur, _: self._show_detail(cur))
        split.addWidget(self.grid)

        # 右侧详情
        detail = QWidget()
        dv = QVBoxLayout(detail)
        dv.setContentsMargins(8, 0, 0, 0)
        self.lbl_preview = QLabel("选择一张素材图")
        self.lbl_preview.setAlignment(Qt.AlignCenter)
        self.lbl_preview.setMinimumSize(280, 200)
        self.lbl_preview.setStyleSheet("background:#232529;border:1px solid #33363c;border-radius:5px;")
        dv.addWidget(self.lbl_preview)
        self.lbl_info = QLabel("—")
        self.lbl_info.setObjectName("muted")
        self.lbl_info.setWordWrap(True)
        dv.addWidget(self.lbl_info)
        dv.addWidget(QLabel("被引用位置（双击跳转编辑器）："))
        self.ref_list = QListWidget()
        self.ref_list.setWordWrap(True)
        self.ref_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.ref_list.itemDoubleClicked.connect(self._jump_ref)
        dv.addWidget(self.ref_list, 1)
        split.addWidget(detail)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)

    # ---------- 数据 ----------
    def reload(self, *_):
        project = self.ctx.current_project()
        self.grid.clear()
        self.lbl_preview.setText("选择一张素材图")
        self.lbl_preview.setPixmap(QPixmap())
        self.lbl_info.setText("—")
        self.ref_list.clear()
        if project is None:
            return
        self._refs = scan_references(project)
        images = set(project.list_images())
        self._missing = set(self._refs.keys()) - images

        flt = self.combo_filter.currentText()
        kw = self.edit_filter.text().strip().lower()
        by_refs = self.combo_sort.currentText() == "按引用次数"

        def ref_count(name):
            return len(self._refs.get(name, []))

        entries = []
        for name in images | self._missing:
            missing = name in self._missing
            count = ref_count(name)
            if flt == "被引用" and count == 0:
                continue
            if flt == "未引用" and (count > 0 or missing):
                continue
            if flt == "缺失素材" and not missing:
                continue
            if kw and kw not in name.lower():
                continue
            entries.append((name, missing, count))
        entries.sort(key=lambda e: (e[1], -e[2] if by_refs else 0, e[0]))

        for name, missing, count in entries:
            if missing:
                icon = self._missing_icon()
                text = f"{name}\n缺失 · 被 {count} 处引用"
            else:
                icon = self._thumb(project.image_path(name))
                text = f"{name}\n引用 {count}"
            item = QListWidgetItem(icon, text)
            item.setData(Qt.UserRole, name)
            item.setData(Qt.UserRole + 1, missing)
            item.setSizeHint(QSize(THUMB + 28, THUMB + 44))
            if missing:
                item.setForeground(QBrush(QColor("#f85149")))
            elif count == 0:
                item.setForeground(QBrush(QColor("#8b8f96")))
            self.grid.addItem(item)
        self.lbl_info.setText(f"共 {len(entries)} 项 · 缺失 {len(self._missing)} 张 · "
                              f"未引用 {sum(1 for n in images if ref_count(n) == 0)} 张")

    def _selected(self) -> tuple[str, bool] | None:
        item = self.grid.currentItem()
        if item is None:
            return None
        return item.data(Qt.UserRole), item.data(Qt.UserRole + 1)

    def _show_detail(self, item):
        self.ref_list.clear()
        if item is None:
            return
        name = item.data(Qt.UserRole)
        missing = item.data(Qt.UserRole + 1)
        project = self.ctx.current_project()
        refs = self._refs.get(name, [])
        if missing:
            self.lbl_preview.setText(f"{name}\n文件不存在")
            self.lbl_info.setText(f"❌ 素材缺失 —— 被 {len(refs)} 处脚本引用，"
                                  f"用“替换/截图裁剪”补上同名文件即可修复")
        else:
            path = project.image_path(name)
            pm = QPixmap(str(path))
            self.lbl_preview.setPixmap(pm.scaled(self.lbl_preview.size(),
                                                 Qt.KeepAspectRatio, Qt.SmoothTransformation))
            size_kb = path.stat().st_size / 1024 if path.exists() else 0
            self.lbl_info.setText(f"{name} · {pm.width()}×{pm.height()} px · {size_kb:.0f} KB · "
                                  f"被 {len(refs)} 处引用")
        for r in refs:
            li = QListWidgetItem(f"{r.file}.txt : 行 {r.line_no}")
            li.setData(Qt.UserRole, (r.file, r.line_no))
            li.setToolTip(r.text)
            self.ref_list.addItem(li)

    def _jump_ref(self, item):
        if self.open_event_fn:
            file, line = item.data(Qt.UserRole)
            self.open_event_fn(file, line)

    # ---------- 图标 ----------
    def _thumb(self, path) -> QPixmap:
        pm = QPixmap(str(path))
        if pm.isNull():
            return QPixmap()
        return pm.scaled(THUMB, THUMB, Qt.KeepAspectRatio, Qt.SmoothTransformation)

    @staticmethod
    def _missing_icon() -> QPixmap:
        pm = QPixmap(THUMB, THUMB)
        pm.fill(QColor("#3a2325"))
        p = QPainter(pm)
        p.setPen(QColor("#f85149"))
        f = p.font()
        f.setPointSize(12)
        p.setFont(f)
        p.drawText(pm.rect(), Qt.AlignCenter, "缺失")
        p.end()
        return pm

    # ---------- 操作 ----------
    def _crop_new(self):
        project = self.ctx.current_project()
        if project is None:
            return
        win = self.window()
        win.hide()
        from PySide6.QtWidgets import QApplication
        QApplication.processEvents()
        import time as _t
        _t.sleep(0.4)          # 等窗口完全隐藏再截屏
        dlg = CropDialog(self)
        ok = dlg.exec()
        win.show()
        if not ok or dlg.cropped is None:
            return
        # 命名
        default = "new_material.png"
        while True:
            name, ok = QInputDialog.getText(self, "保存素材", "素材文件名（.png）",
                                            text=default)
            if not ok:
                win.show()
                return
            name = name.strip()
            if not name.lower().endswith(".png"):
                name += ".png"
            if not name or name == ".png":
                continue
            if project.image_path(name).exists():
                if QMessageBox.question(self, "覆盖",
                                        f"{name} 已存在，覆盖吗？") != QMessageBox.Yes:
                    continue
            break
        self._save_pil(dlg.cropped, project.image_path(name))
        self.ctx.logger.success(f"新增素材 {name}（{dlg.cropped.width}×{dlg.cropped.height}）")
        self.reload()
        # 立即匹配测试
        if QMessageBox.question(self, "匹配测试", f"立即对 {name} 做屏幕匹配测试？") == QMessageBox.Yes:
            MatchTestDialog(project, str(project.image_path(name)), self).exec()

    @staticmethod
    def _save_pil(pil_img, path):
        import cv2
        arr = np.array(pil_img.convert("RGB"))[:, :, ::-1].copy()  # RGB→BGR
        cv2.imencode(".png", arr)[1].tofile(str(path))

    def _replace_image(self):
        sel = self._selected()
        project = self.ctx.current_project()
        if sel is None or project is None:
            return
        name, missing = sel
        path, _ = QFileDialog.getOpenFileName(self, f"选择替换 {name} 的新图片",
                                              "", "图片 (*.png *.jpg *.jpeg)")
        if not path:
            return
        if not missing:
            dlg = QMessageBox(self)
            dlg.setWindowTitle("确认替换")
            dlg.setText(f"用 {path.split('/')[-1].split(chr(92))[-1]} 替换 {name}？\n"
                        f"旧图会备份到 log/.trash/")
            old = QPixmap(str(project.image_path(name)))
            new = QPixmap(path)
            dlg.setIconPixmap(new.scaled(320, 200, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            dlg.setInformativeText(f"（新图 {new.width()}×{new.height()} / "
                                   f"旧图 {old.width()}×{old.height()}）")
            dlg.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
            if dlg.exec() != QMessageBox.Yes:
                return
            self.ctx.logger.trash_file(str(project.image_path(name)))
        shutil.copy(path, project.image_path(name))
        self._hot_reload_cache(name)
        self.ctx.logger.success(f"素材已替换：{name}")
        self.reload()

    def _hot_reload_cache(self, name: str):
        """运行中直接更新内存缓存，不必重启脚本。"""
        import cv2
        ctx = self.ctx.runner.ctx
        if ctx is not None and name in ctx.cache:
            img = cv2.imdecode(np.fromfile(str(self.ctx.current_project().image_path(name)),
                                           dtype=np.uint8), cv2.IMREAD_COLOR)
            if img is not None:
                ctx.cache.set(name, img)
                self.ctx.logger.info(f"已热更新运行中的素材缓存：{name}")

    def _delete_image(self):
        sel = self._selected()
        project = self.ctx.current_project()
        if sel is None or project is None:
            return
        name, missing = sel
        refs = self._refs.get(name, [])
        if missing:
            QMessageBox.information(self, "缺失素材", "该素材文件本就不存在，"
                                    "补图请在编辑器中修正引用或用替换功能。")
            return
        warn = f"确定删除 {name}？"
        if refs:
            warn += f"\n\n⚠ 它仍被 {len(refs)} 处脚本引用，删除后相关行将直接失效！"
        if QMessageBox.question(self, "删除素材", warn) != QMessageBox.Yes:
            return
        self.ctx.logger.trash_file(str(project.image_path(name)))
        ctx = self.ctx.runner.ctx
        if ctx is not None:
            ctx.cache.images.pop(name, None)
        self.ctx.logger.info(f"素材已删除（备份在 log/.trash）：{name}")
        self.reload()

    def _test_image(self):
        sel = self._selected()
        project = self.ctx.current_project()
        if sel is None or project is None:
            return
        name, missing = sel
        if missing:
            QMessageBox.information(self, "缺失素材", "文件不存在，无法测试")
            return
        MatchTestDialog(project, str(project.image_path(name)), self).exec()

    # ---------- 项目切换 ----------
    def on_project_changed(self):
        self.reload()
