"""素材匹配测试对话框：对当前屏幕实时测试一张素材图。"""
import os

import cv2
import numpy as np
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (QCheckBox, QDialog, QDoubleSpinBox, QFormLayout,
                               QHBoxLayout, QLabel, QPushButton, QVBoxLayout)

from core.matcher import Matcher


class MatchTestDialog(QDialog):
    def __init__(self, project, image_path: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"匹配测试 - {os.path.basename(image_path)}")
        self.resize(760, 480)
        self.template = cv2.imdecode(np.fromfile(image_path, dtype=np.uint8), cv2.IMREAD_COLOR)
        self.threshold = float(project.data.get("match_threshold", 0.006))

        self.matcher = Matcher(self.threshold)
        self._result = None

        # ---------- UI ----------
        root = QVBoxLayout(self)
        top = QHBoxLayout()
        left = QVBoxLayout()
        self.preview = QLabel("素材图")
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumSize(280, 180)
        self.preview.setStyleSheet("background:#232529;border:1px solid #33363c;border-radius:5px;")
        left.addWidget(self.preview)

        form = QFormLayout()
        self.spin_threshold = QDoubleSpinBox()
        self.spin_threshold.setRange(0.001, 0.1)
        self.spin_threshold.setSingleStep(0.001)
        self.spin_threshold.setDecimals(4)
        self.spin_threshold.setValue(self.threshold)
        self.spin_threshold.valueChanged.connect(self._on_threshold)
        form.addRow("阈值（越小越严格）", self.spin_threshold)
        self.label_score = QLabel("—")
        self.label_verdict = QLabel("点击下方按钮测试")
        self.label_verdict.setStyleSheet("font-weight:600;")
        form.addRow("匹配分数", self.label_score)
        form.addRow("判定", self.label_verdict)
        left.addLayout(form)

        btn_row = QHBoxLayout()
        self.btn_test = QPushButton("测试当前屏幕")
        self.btn_test.clicked.connect(self.test_now)
        self.chk_auto = QCheckBox("每 1.2s 自动")
        self.chk_auto.toggled.connect(self._toggle_auto)
        btn_row.addWidget(self.btn_test)
        btn_row.addWidget(self.chk_auto)
        btn_row.addStretch()
        left.addLayout(btn_row)
        left.addStretch()

        right = QVBoxLayout()
        self.screen_view = QLabel("命中位置预览")
        self.screen_view.setAlignment(Qt.AlignCenter)
        self.screen_view.setMinimumSize(380, 240)
        self.screen_view.setStyleSheet("background:#232529;border:1px solid #33363c;border-radius:5px;")
        tip = QLabel("预览中的红框 = 模板在屏幕上的最佳匹配位置")
        tip.setObjectName("muted")
        right.addWidget(self.screen_view)
        right.addWidget(tip)

        top.addLayout(left, 1)
        top.addLayout(right, 2)
        root.addLayout(top)

        self._timer = QTimer(self)
        self._timer.setInterval(1200)
        self._timer.timeout.connect(self.test_now)

        self._show_template()
        self.test_now()

    # ---------- 逻辑 ----------
    def _show_template(self):
        if self.template is None:
            self.preview.setText("素材图加载失败")
            return
        pix = self._cv2_to_pixmap(self.template)
        self.preview.setPixmap(pix.scaled(self.preview.size(), Qt.KeepAspectRatio,
                                          Qt.SmoothTransformation))

    def _on_threshold(self):
        self.threshold = self.spin_threshold.value()
        self.matcher.threshold = self.threshold
        self._render_result()

    def test_now(self):
        if self.template is None:
            return
        screen = Matcher.grab_screen()
        score, center = Matcher.raw_score(screen, self.template)
        self._result = (score, center, screen)
        self._render_result()

    def _render_result(self):
        if not self._result:
            return
        score, center, screen = self._result
        if score is None:
            self.label_score.setText("无法比较")
            self.label_verdict.setText("未命中")
            self.label_verdict.setStyleSheet("color:#f85149;font-weight:600;")
            return
        self.label_score.setText(f"{score:.6f}（阈值 {self.threshold:.4f}）")
        hit = score <= self.threshold
        self.label_verdict.setText("✓ 命中" if hit else "✗ 未命中")
        self.label_verdict.setStyleSheet(
            "color:#3fb950;font-weight:600;" if hit else "color:#f85149;font-weight:600;")
        # 屏幕缩略图 + 红框
        disp = screen.copy()
        if center:
            th, tw = self.template.shape[:2]
            cv2.rectangle(disp, (center[0] - tw // 2, center[1] - th // 2),
                          (center[0] + tw // 2, center[1] + th // 2), (0, 0, 255), 3)
        pix = self._cv2_to_pixmap(disp)
        self.screen_view.setPixmap(pix.scaled(self.screen_view.size(), Qt.KeepAspectRatio,
                                              Qt.SmoothTransformation))

    def _toggle_auto(self, on: bool):
        if on:
            self._timer.start()
        else:
            self._timer.stop()

    @staticmethod
    def _cv2_to_pixmap(img) -> QPixmap:
        rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
        h, w, ch = rgb.shape
        qimg = QImage(rgb.data, w, h, ch * w, QImage.Format_RGB888)
        return QPixmap.fromImage(qimg.copy())
