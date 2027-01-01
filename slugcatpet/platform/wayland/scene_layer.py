"""用较小的 Wayland 子表面提交桌宠动画。"""

from PySide6.QtCore import QEvent, QRect, Qt
from PySide6.QtGui import QBackingStore, QPainter, QRegion, QWindow


def scene_crop(bounds: QRect, contents: QRect) -> QRect:
    # 对齐到 120 个逻辑像素，匹配 Wayland 分数缩放的步进，避免裁剪产生亚像素偏移。
    step = 120
    padded = contents.adjusted(-40, -40, 40, 40)
    left = padded.left() // step * step
    top = padded.top() // step * step
    right = (padded.right() // step + 1) * step
    bottom = (padded.bottom() // step + 1) * step
    return QRect(left, top, right - left, bottom - top).intersected(bounds)


class SceneLayer(QWindow):
    def __init__(self, parent: QWindow, draw):
        super().__init__(parent)
        self.setFlag(Qt.WindowType.WindowTransparentForInput)
        fmt = parent.format()
        fmt.setAlphaBufferSize(8)
        self.setFormat(fmt)
        self._store = QBackingStore(self)
        self._needs_full = True
        self._buffer_layout = None
        self._pending_damage = QRegion()
        self._draw = draw
        self._font = None

    def exposeEvent(self, event):
        self._needs_full = True

    def event(self, event):
        if event.type() == QEvent.Type.UpdateRequest and self._font is not None and self.isExposed():
            self._flush()
        elif event.type() == QEvent.Type.Hide:
            self._font = None
            self._pending_damage = QRegion()
            self._needs_full = True
        return super().event(event)

    def present(self, region: QRegion, font) -> bool:
        if not self.isExposed():
            return False
        self._font = font
        self._pending_damage += region
        if self._needs_full or self._buffer_layout != (self.geometry(), self.devicePixelRatio()):
            self._flush()
        elif not self._pending_damage.isEmpty():
            # 合成器忙时，Qt 合并等待中的刷新。只提交最新画面及累计的变化区域。
            self.requestUpdate()
        return True

    def _flush(self):
        origin = self.position()
        layout = (self.geometry(), self.devicePixelRatio())
        if self._needs_full or self._buffer_layout != layout:
            damage = QRegion(QRect(0, 0, self.width(), self.height()))
        else:
            damage = self._pending_damage.intersected(self.geometry()).translated(-origin)
        self._pending_damage = QRegion()
        if damage.isEmpty():
            return
        self._needs_full = False
        self._buffer_layout = layout
        self._store.resize(self.size())
        self._store.beginPaint(damage)
        painter = QPainter(self._store.paintDevice())
        try:
            painter.setFont(self._font)
            painter.setClipRegion(damage)
            painter.setViewport(QRect(0, 0, self.width(), self.height()))
            painter.setWindow(QRect(origin, self.size()))
            self._draw(painter)
        finally:
            painter.end()
            self._store.endPaint()
        self._store.flush(damage)
