"""页面基类。"""
from __future__ import annotations

from PySide6.QtWidgets import QVBoxLayout, QWidget


class Page(QWidget):
    title = "页面"
    subtitle = ""

    def __init__(self, ctx, main_window=None, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.mw = main_window
        self.root = QVBoxLayout(self)
        self.root.setContentsMargins(24, 20, 24, 20)
        self.root.setSpacing(16)
        self.build()

    def build(self) -> None:  # pragma: no cover - 子类实现
        pass

    def refresh(self) -> None:  # pragma: no cover - 子类实现
        pass

    def on_show(self) -> None:
        self.refresh()

    # 便捷方法
    def toast(self, text: str, kind: str = "info") -> None:
        from ui.widgets.common import Toast

        Toast.show(self, text, kind)
