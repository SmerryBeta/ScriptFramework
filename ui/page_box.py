"""箱子识别页：选日期→识别→汇总表/趋势图→失败人工复核→CSV。"""
import os

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import (QComboBox, QFileDialog, QGroupBox, QHBoxLayout,
                               QHBoxLayout as _H, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMessageBox, QProgressBar,
                               QPushButton, QScrollArea, QSpinBox, QSplitter,
                               QTableWidget, QTableWidgetItem, QVBoxLayout,
                               QWidget)

from boxtool import recognizer, stats
from boxtool.recognizer import ResultStore

CHART_COLORS = {"饼干": "#e3b341", "猛兽钱钱": "#3fb950", "扭蛋币": "#58a6ff"}


class RecognizeWorker(QThread):
    progressed = Signal(int, int)
    done = Signal(dict)
    failed = Signal(str)

    def __init__(self, folder, mode, store):
        super().__init__()
        self.folder = folder
        self.mode = mode
        self.store = store
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def run(self):
        try:
            res = recognizer.recognize_folder(
                self.folder, self.mode, self.store,
                progress=lambda d, t: self.progressed.emit(d, t),
                cancelled=lambda: self._cancel)
            self.done.emit(res)
        except Exception as e:
            self.failed.emit(str(e))


class BarChart(QWidget):
    """按日汇总的分组柱状图（最近 N 个日期）。"""

    def __init__(self):
        super().__init__()
        self.rows: list[dict] = []
        self.setMinimumHeight(200)

    def set_data(self, rows: list[dict]):
        self.rows = rows[-14:]
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor("#232529"))
        if not self.rows:
            p.setPen(QColor("#8b8f96"))
            p.drawText(self.rect(), Qt.AlignCenter, "识别后这里显示每日奖励趋势")
            return
        w, h = self.width(), self.height()
        left, bottom, top = 46, 34, 26
        max_v = max(1, max(max(r[k] for k in CHART_COLORS) for r in self.rows))
        plot_w, plot_h = w - left - 10, h - bottom - top
        n = len(self.rows)
        slot = plot_w / n
        bar_w = min(16, slot / 4.2)

        # 轴线与刻度
        p.setPen(QColor("#44474e"))
        p.drawLine(left, h - bottom, w - 10, h - bottom)
        p.setPen(QColor("#8b8f96"))
        f = p.font()
        f.setPointSize(8)
        p.setFont(f)
        for i in range(5):
            v = max_v * (4 - i) / 4
            y = top + plot_h * i / 4
            p.setPen(QColor("#33363c"))
            p.drawLine(left, y, w - 10, y)
            p.setPen(QColor("#8b8f96"))
            p.drawText(2, y - 6, 40, 14, Qt.AlignRight, str(int(v)))

        for i, row in enumerate(self.rows):
            x0 = left + slot * i + slot / 2 - bar_w * 1.5
            for j, key in enumerate(CHART_COLORS):
                v = row[key]
                bh = plot_h * v / max_v
                x = x0 + j * bar_w * 1.05
                y = h - bottom - bh
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(CHART_COLORS[key]))
                p.drawRect(x, y, bar_w, bh)
                if v > 0 and bar_w > 9:
                    p.setPen(QColor("#dfe1e5"))
                    p.drawText(x - 6, y - 12, bar_w + 12, 12, Qt.AlignCenter, str(v))
            label = row["date"][-5:] if row["date"] != "未知日期" else "?"
            p.setPen(QColor("#8b8f96"))
            p.drawText(left + slot * i, h - bottom + 4, slot, 18, Qt.AlignCenter, label)

        # 图例
        lx = w - 250
        p.setPen(QColor("#dfe1e5"))
        p.drawText(lx - 40, 10, 40, 16, Qt.AlignRight, "图例:")
        for j, key in enumerate(CHART_COLORS):
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(CHART_COLORS[key]))
            p.drawRect(lx + j * 80, 12, 10, 10)
            p.setPen(QColor("#dfe1e5"))
            f.setPointSize(8)
            p.setFont(f)
            p.drawText(lx + 14 + j * 80, 8, 66, 16, Qt.AlignLeft, key)
        p.end()


class BoxPage(QWidget):
    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self.store = ResultStore(os.path.join(os.path.dirname(__file__), "..",
                                              "boxtool", "results.json"))
        self.worker: RecognizeWorker | None = None
        self._build_ui()
        self._refresh_dates()
        self._refresh_table()

    # ---------- UI ----------
    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)

        top = QGroupBox("识别")
        tv = QVBoxLayout(top)
        row = QHBoxLayout()
        self.edit_dir = QLineEdit(str(self.ctx.config.get("box_log_dir", "../log")))
        btn_browse = QPushButton("浏览…")
        btn_browse.clicked.connect(self._browse_dir)
        self.combo_date = QComboBox()
        self.combo_date.setMinimumWidth(180)
        btn_refresh = QPushButton("刷新日期")
        btn_refresh.clicked.connect(self._refresh_dates)
        self.combo_mode = QComboBox()
        self.combo_mode.addItem("OCR + 模板匹配", "ocr")
        self.combo_mode.addItem("仅模板匹配（快）", "template")
        if not recognizer.ocr_available():
            self.combo_mode.setCurrentIndex(1)
            self.combo_mode.setItemText(0, "OCR + 模板匹配（PaddleOCR 不可用）")
        self.btn_run = QPushButton("识别所选日期")
        self.btn_run.setObjectName("primary")
        self.btn_run.clicked.connect(self._run)
        self.btn_cancel = QPushButton("取消")
        self.btn_cancel.clicked.connect(self._cancel)
        self.btn_cancel.setEnabled(False)
        btn_csv = QPushButton("导出 CSV")
        btn_csv.clicked.connect(self._export_csv)
        for w in (self.edit_dir, btn_browse, self.combo_date, btn_refresh,
                  self.combo_mode, self.btn_run, self.btn_cancel, btn_csv):
            row.addWidget(w)
        row.setStretch(0, 1)
        tv.addLayout(row)
        self.progress = QProgressBar()
        self.progress.setVisible(False)
        self.lbl_progress = QLabel("")
        self.lbl_progress.setObjectName("muted")
        tv.addWidget(self.progress)
        tv.addWidget(self.lbl_progress)
        root.addWidget(top)

        split = QSplitter(Qt.Vertical)
        root.addWidget(split, 1)

        # 表格 + 图表
        mid = QWidget()
        mv = QVBoxLayout(mid)
        mv.setContentsMargins(0, 0, 0, 0)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["日期", "饼干", "猛兽钱钱", "扭蛋币",
                                              "有效识别", "未识别"])
        self.table.itemSelectionChanged.connect(self._on_date_selected)
        self.table.setColumnWidth(0, 110)
        mv.addWidget(self.table)
        self.chart = BarChart()
        mv.addWidget(self.chart)
        split.addWidget(mid)

        # 失败复核
        review_box = QGroupBox("未识别截图人工复核（选中上表日期后显示）")
        rv = QVBoxLayout(review_box)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.review_host = QWidget()
        self.review_lay = QVBoxLayout(self.review_host)
        self.review_lay.setAlignment(Qt.AlignTop)
        self.scroll.setWidget(self.review_host)
        rv.addWidget(self.scroll)
        self.review_box = review_box
        review_box.setVisible(False)
        split.addWidget(review_box)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)

    # ---------- 目录/日期 ----------
    def _browse_dir(self):
        d = QFileDialog.getExistingDirectory(self, "选择日志根目录", self.edit_dir.text())
        if d:
            self.edit_dir.setText(d)
            self.ctx.config.set("box_log_dir", d)
            self._refresh_dates()

    def _refresh_dates(self):
        self.combo_date.blockSignals(True)
        self.combo_date.clear()
        root = self.edit_dir.text().strip()
        if os.path.isdir(root):
            dates = [n for n in sorted(os.listdir(root), reverse=True)
                     if os.path.isdir(os.path.join(root, n)) and "PicLogger" in n]
            self.combo_date.addItems(dates)
        self.combo_date.blockSignals(False)

    # ---------- 识别 ----------
    def _run(self):
        if self.worker is not None and self.worker.isRunning():
            return
        date_dir = self.combo_date.currentText()
        if not date_dir:
            QMessageBox.information(self, "提示", "先选择一个日期目录（ *_PicLogger ）")
            return
        folder = os.path.join(self.edit_dir.text().strip(), date_dir)
        if not os.path.isdir(folder):
            QMessageBox.warning(self, "提示", f"目录不存在：{folder}")
            return
        self.ctx.config.set("box_log_dir", self.edit_dir.text().strip())
        self.worker = RecognizeWorker(folder, self.combo_mode.currentData(), self.store)
        self.worker.progressed.connect(self._on_progress)
        self.worker.done.connect(self._on_done)
        self.worker.failed.connect(self._on_failed)
        self.progress.setVisible(True)
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        self.btn_run.setEnabled(False)
        self.btn_cancel.setEnabled(True)
        self.lbl_progress.setText(f"正在识别 {date_dir} …（首次 OCR 初始化可能要等一会）")
        self.worker.start()

    def _cancel(self):
        if self.worker:
            self.worker.cancel()

    def _on_progress(self, done: int, total: int):
        self.progress.setRange(0, max(1, total))
        self.progress.setValue(done)
        self.lbl_progress.setText(f"{done}/{total}")

    def _on_done(self, _results: dict):
        self._finish_run()
        self.lbl_progress.setText("识别完成")
        self._refresh_table()

    def _on_failed(self, msg: str):
        self._finish_run()
        self.lbl_progress.setText(f"识别失败：{msg}")
        self.ctx.logger.error(f"箱子识别失败：{msg}")

    def _finish_run(self):
        self.btn_run.setEnabled(True)
        self.btn_cancel.setEnabled(False)
        self.progress.setVisible(False)

    # ---------- 汇总 ----------
    def _refresh_table(self):
        rows = stats.aggregate(self.store.all())
        self.table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            vals = [r["date"], str(r["饼干"]), str(r["猛兽钱钱"]), str(r["扭蛋币"]),
                    str(r["valid"]), str(r["invalid"])]
            for j, v in enumerate(vals):
                item = QTableWidgetItem(v)
                if j == 0:
                    item.setData(Qt.UserRole, r["date"])
                if j == 5 and int(v) > 0:
                    item.setForeground(QColor("#d29922"))
                self.table.setItem(i, j, item)
        self.chart.set_data(rows)

    # ---------- 人工复核 ----------
    def _on_date_selected(self):
        # 清空旧行
        while self.review_lay.count():
            item = self.review_lay.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()
        items = self.table.selectedItems()
        self.review_box.setVisible(bool(items))
        if not items:
            return
        date = items[0].data(Qt.UserRole)
        invalid = [(path, e) for path, e in self.store.all().items()
                   if stats.date_of(path) == date and not e.get("prize")]
        if not invalid:
            lab = QLabel("该日期全部识别成功 ✔")
            lab.setObjectName("muted")
            self.review_lay.addWidget(lab)
            return
        for path, entry in invalid[:60]:
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(2, 2, 2, 2)
            thumb = QLabel()
            pm = QPixmap(path)
            if not pm.isNull():
                thumb.setPixmap(pm.scaledToHeight(56, Qt.SmoothTransformation))
            name = QLabel(os.path.basename(path))
            name.setMinimumWidth(140)
            combo = QComboBox()
            combo.addItem("未判定", "")
            for p in ("饼干", "猛兽钱钱", "扭蛋币"):
                combo.addItem(p, p)
            combo.setCurrentIndex(0)
            spin = QSpinBox()
            spin.setRange(1, 999)
            spin.setValue(1)
            combo.currentIndexChanged.connect(
                lambda _ix, p=path, c=combo, s=spin: self._manual_fix(p, c, s))
            spin.valueChanged.connect(
                lambda _v, p=path, c=combo, s=spin: self._manual_fix(p, c, s))
            h.addWidget(thumb)
            h.addWidget(name)
            h.addWidget(combo)
            h.addWidget(spin)
            h.addStretch()
            tip = QLabel((entry.get("raw") or "").replace("\n", " ")[:60])
            tip.setObjectName("muted")
            h.addWidget(tip)
            self.review_lay.addWidget(row)

    def _manual_fix(self, path: str, combo: QComboBox, spin: QSpinBox):
        prize = combo.currentData()
        entry = self.store.get(path)
        if entry is None:
            return
        entry["prize"] = prize or None
        entry["num"] = spin.value() if prize else 0
        entry["mode"] = "manual"
        self.store.put(path, entry)
        self.store.save()
        self._refresh_table()

    # ---------- 导出 ----------
    def _export_csv(self):
        path, _ = QFileDialog.getSaveFileName(self, "导出 CSV", "box_rewards.csv",
                                              "CSV (*.csv)")
        if path:
            stats.export_csv(stats.aggregate(self.store.all()), path)
            self.ctx.logger.info(f"箱子统计已导出：{path}")
