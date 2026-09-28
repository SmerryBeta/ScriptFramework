"""全屏截图 → 橡皮筋框选 → 裁剪出新素材图。

用法（调用方负责先隐藏主窗口并等待截图瞬间）：
    dlg = CropDialog(parent)
    if dlg.exec() == QDialog.Accepted and dlg.cropped is not None:
        ...保存 dlg.cropped（PIL.Image，RGB）
"""
import pyautogui
from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QBrush, QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QDialog, QLabel, QRubberBand, QVBoxLayout)


class CropDialog(QDialog):
    MAG_SIZE = 110       # 放大镜取景边长（源图像素）
    MAG_SCALE = 4

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setCursor(Qt.CrossCursor)
        self.setModal(True)

        shot = pyautogui.screenshot()  # 调用方需先隐藏主窗口再构造本对话框
        self._pixmap = QPixmap.fromImage(self._pil_to_qimage(shot))
        self._shot = shot
        self.cropped = None            # PIL.Image
        self._origin = QPoint()
        self._rubber = QRubberBand(QRubberBand.Rectangle, self)
        self._hint = "拖动鼠标框选素材区域（贴边裁剪，不要带背景）  Enter=确认  Esc=取消"
        self._mag = QLabel(self)
        self._mag.setFixedSize(self.MAG_SIZE * self.MAG_SCALE, self.MAG_SIZE * self.MAG_SCALE)
        self._mag.hide()

    # ---------- 事件 ----------
    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._origin = e.position().toPoint()
            self._rubber.setGeometry(QRect(self._origin, QPoint()))
            self._rubber.show()

    def mouseMoveEvent(self, e):
        if not self._origin.isNull():
            self._rubber.setGeometry(QRect(self._origin, e.position().toPoint()).normalized())
        self._update_magnifier(e.position().toPoint())

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._update_magnifier(e.position().toPoint())

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.reject()
        elif e.key() in (Qt.Key_Return, Qt.Key_Enter):
            self._confirm()
        else:
            super().keyPressEvent(e)

    def paintEvent(self, _):
        p = QPainter(self)
        p.drawPixmap(0, 0, self._pixmap)
        # 顶部提示条
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 170))
        p.drawRect(0, 0, self.width(), 34)
        p.setPen(QColor("#ffffff"))
        p.drawText(QRect(0, 0, self.width(), 34), Qt.AlignCenter, self._hint)

    # ---------- 内部 ----------
    def _confirm(self):
        r = self._rubber.geometry()
        if r.width() < 4 or r.height() < 4:
            self.reject()
            return
        # 屏幕缩放（DPI）下 rubber 坐标为逻辑像素，截图为物理像素
        ratio = self.devicePixelRatioF() if self.devicePixelRatioF() > 0 else 1.0
        phys = QRect(int(r.x() * ratio), int(r.y() * ratio),
                     int(r.width() * ratio), int(r.height() * ratio))
        phys = phys.intersected(QRect(0, 0, self._shot.width, self._shot.height))
        if phys.width() < 4 or phys.height() < 4:
            self.reject()
            return
        self.cropped = self._shot.crop((phys.x(), phys.y(),
                                        phys.x() + phys.width(), phys.y() + phys.height()))
        self.accept()

    def _update_magnifier(self, pos: QPoint):
        ratio = self.devicePixelRatioF() if self.devicePixelRatioF() > 0 else 1.0
        px, py = int(pos.x() * ratio), int(pos.y() * ratio)
        x0 = max(0, min(px - self.MAG_SIZE // 2, self._shot.width - self.MAG_SIZE))
        y0 = max(0, min(py - self.MAG_SIZE // 2, self._shot.height - self.MAG_SIZE))
        region = self._shot.crop((x0, y0, x0 + self.MAG_SIZE, y0 + self.MAG_SIZE))
        pix = QPixmap.fromImage(self._pil_to_qimage(region))
        self._mag.setPixmap(pix.scaled(self._mag.size(), Qt.KeepAspectRatio,
                                       Qt.FastTransformation))
        lx = min(max(pos.x() + 18, 0), max(0, self.width() - self._mag.width() - 4))
        ly = min(max(pos.y() + 18, 0), max(0, self.height() - self._mag.height() - 4))
        self._mag.move(lx, ly)
        self._mag.show()
        self._mag.raise_()

    @staticmethod
    def _pil_to_qimage(pil_img):
        from PySide6.QtGui import QImage
        img = pil_img.convert("RGB")
        data = img.tobytes("raw", "RGB")
        qimg = QImage(data, img.width, img.height, img.width * 3, QImage.Format_RGB888)
        return qimg.copy()  # 深拷贝脱离 bytes 生命周期
