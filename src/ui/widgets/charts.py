"""轻量自绘图表（无第三方依赖，随主题变色）。"""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget

from ui import theme


class BarChart(QWidget):
    """柱状图：用于日课时分布、教室使用率等轻量展示。"""

    def __init__(self, parent=None, height: int = 150):
        super().__init__(parent)
        self.values: list[float] = []
        self.labels: list[str] = []
        self.color = theme.c("primary")
        self.suffix = ""
        self.setMinimumHeight(height)

    def set_data(self, labels: list[str], values: list[float], color: str | None = None,
                 suffix: str = "") -> None:
        self.labels = labels
        self.values = values
        self.color = color or theme.c("primary")
        self.suffix = suffix
        self.update()

    def paintEvent(self, event) -> None:
        if not self.values:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w, h = self.width(), self.height()
        pad_b = 22
        pad_t = 16
        max_v = max(self.values) or 1
        n = len(self.values)
        gap = 12
        bar_w = max(10.0, (w - gap * (n + 1)) / n)
        base_y = h - pad_b
        for i, v in enumerate(self.values):
            x = gap + i * (bar_w + gap)
            bh = (base_y - pad_t) * (v / max_v)
            rect = QRectF(x, base_y - bh, bar_w, bh)
            col = QColor(self.color)
            if i % 2 == 1:
                col = col.lighter(112)
            p.setPen(Qt.NoPen)
            p.setBrush(col)
            p.drawRoundedRect(rect, 5, 5)
            # 数值
            p.setPen(QColor(theme.c("text")))
            f = QFont(self.font())
            f.setPointSizeF(8)
            f.setBold(True)
            p.setFont(f)
            p.drawText(QRectF(x - 6, base_y - bh - 16, bar_w + 12, 14), Qt.AlignCenter,
                       f"{v:g}{self.suffix}")
            # 标签
            p.setPen(QColor(theme.c("muted")))
            f.setBold(False)
            f.setPointSizeF(7.6)
            p.setFont(f)
            p.drawText(QRectF(x - 10, base_y + 2, bar_w + 20, 16), Qt.AlignCenter,
                       self.labels[i] if i < len(self.labels) else "")
        p.setPen(QPen(QColor(theme.c("border")), 1))
        p.drawLine(8, base_y, w - 8, base_y)
        p.end()


class ProgressRing(QWidget):
    """环形进度（用于完成率展示）。"""

    def __init__(self, parent=None, size: int = 96):
        super().__init__(parent)
        self.value = 0.0
        self.text = ""
        self.color = theme.c("primary")
        self.setFixedSize(size, size)

    def set_value(self, value: float, text: str = "", color: str | None = None) -> None:
        self.value = max(0.0, min(1.0, value))
        self.text = text or f"{self.value * 100:.0f}%"
        self.color = color or theme.c("primary")
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        side = min(self.width(), self.height())
        rect = QRectF(6, 6, side - 12, side - 12)
        pen = QPen(QColor(theme.c("border")), 9)
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        p.drawArc(rect, 0, 360 * 16)
        pen.setColor(QColor(self.color))
        p.setPen(pen)
        p.drawArc(rect, 90 * 16, -int(360 * 16 * self.value))
        p.setPen(QColor(theme.c("text")))
        f = QFont(self.font())
        f.setPointSizeF(13)
        f.setBold(True)
        p.setFont(f)
        p.drawText(rect, Qt.AlignCenter, self.text)
        p.end()
