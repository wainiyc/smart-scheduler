"""通用 UI 组件：卡片、统计卡、表格、表单弹窗、Toast、忙碌遮罩等。"""
from __future__ import annotations

from typing import Any, Callable, Iterable

from PySide6.QtCore import (QDate, QEasingCurve, QEvent, QObject, QPropertyAnimation,
                            QSize, Qt, QTime, QTimer, Signal)
from PySide6.QtGui import QColor, QFont, QGuiApplication
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDateEdit, QDialog, QDialogButtonBox,
                               QDoubleSpinBox, QFrame, QGraphicsOpacityEffect, QGridLayout,
                               QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPlainTextEdit,
                               QProgressBar, QPushButton, QSizePolicy, QSpinBox, QTableWidget,
                               QTableWidgetItem, QTimeEdit, QVBoxLayout, QWidget)

from ui import theme


# ----------------------------------------------------------------------------
# 基础容器
# ----------------------------------------------------------------------------
class Card(QFrame):
    """圆角卡片容器（带内边距与可选标题）。"""

    def __init__(self, title: str = "", hint: str = "", parent=None, padding: int = 16):
        super().__init__(parent)
        self.setObjectName("Card")
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(padding, padding, padding, padding)
        self._layout.setSpacing(12)
        self.header_row: QHBoxLayout | None = None
        if title:
            self.header_row = QHBoxLayout()
            self.header_row.setSpacing(8)
            lb = QLabel(title)
            lb.setObjectName("CardTitle")
            self.header_row.addWidget(lb)
            if hint:
                hb = QLabel(hint)
                hb.setObjectName("CardHint")
                self.header_row.addWidget(hb)
            self.header_row.addStretch(1)
            self._layout.addLayout(self.header_row)

    def body(self) -> QVBoxLayout:
        return self._layout

    def add(self, w, stretch: int = 0) -> None:
        self._layout.addWidget(w, stretch)

    def add_layout(self, lay) -> None:
        self._layout.addLayout(lay)

    # 兼容 QVBoxLayout 风格调用
    def addWidget(self, w, *args, **kwargs) -> None:  # noqa: N802
        self._layout.addWidget(w, *args, **kwargs)

    def addLayout(self, lay) -> None:  # noqa: N802
        self._layout.addLayout(lay)

    def add_header_widget(self, w) -> None:
        if self.header_row is not None:
            self.header_row.addWidget(w)


class StatCard(QFrame):
    """概览统计卡：图标 + 数值 + 标签。"""

    def __init__(self, label: str, value: str, icon_name: str, color: str | None = None,
                 hint: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("Card")
        self.setMinimumHeight(96)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(14)
        color = color or theme.c("primary")

        ico = QLabel()
        ico.setFixedSize(42, 42)
        ico.setAlignment(Qt.AlignCenter)
        ico.setPixmap(theme.icon(icon_name, color, 22).pixmap(QSize(22, 22)))
        _c = QColor(color)
        ico.setStyleSheet(
            f"background: rgba({_c.red()},{_c.green()},{_c.blue()},0.13); border-radius: 12px;")
        lay.addWidget(ico)

        box = QVBoxLayout()
        box.setSpacing(2)
        self.value_lb = QLabel(str(value))
        self.value_lb.setObjectName("StatValue")
        self.value_lb.setStyleSheet(f"color: {theme.c('text')};")
        self.label_lb = QLabel(label)
        self.label_lb.setObjectName("StatLabel")
        box.addWidget(self.value_lb)
        box.addWidget(self.label_lb)
        if hint:
            self.hint_lb = QLabel(hint)
            self.hint_lb.setObjectName("StatDelta")
            box.addWidget(self.hint_lb)
        lay.addLayout(box, 1)

    def set_value(self, value: Any) -> None:
        self.value_lb.setText(str(value))


def divider() -> QFrame:
    f = QFrame()
    f.setObjectName("Divider")
    f.setFrameShape(QFrame.HLine)
    return f


def muted(text: str) -> QLabel:
    lb = QLabel(text)
    lb.setObjectName("Muted")
    lb.setWordWrap(True)
    return lb


def title_label(text: str, level: int = 1) -> QLabel:
    lb = QLabel(text)
    lb.setObjectName("H1" if level == 1 else "H2")
    return lb


def tag(text: str, primary: bool = True) -> QLabel:
    lb = QLabel(text)
    lb.setObjectName("Tag" if primary else "TagGray")
    lb.setAlignment(Qt.AlignCenter)
    return lb


# ----------------------------------------------------------------------------
# 按钮工厂
# ----------------------------------------------------------------------------
def button(text: str, kind: str = "Secondary", icon_name: str | None = None,
           on_click: Callable | None = None, parent=None) -> QPushButton:
    b = QPushButton(text, parent)
    b.setObjectName({"primary": "Primary", "secondary": "Secondary",
                     "danger": "Danger", "ghost": "Ghost", "link": "Link"}.get(kind.lower(), kind))
    b.setCursor(Qt.PointingHandCursor)
    if icon_name:
        color = "#FFFFFF" if kind.lower() == "primary" else (
            theme.c("danger") if kind.lower() == "danger" else theme.c("muted"))
        b.setIcon(theme.icon(icon_name, color, 16))
        b.setIconSize(QSize(16, 16))
    if on_click:
        b.clicked.connect(on_click)
    return b


# ----------------------------------------------------------------------------
# 数据表格
# ----------------------------------------------------------------------------
class Table(QTableWidget):
    """统一风格的只读数据表格：斑马纹、深色表头、行选中、支持导出。"""

    rowActivated = Signal(dict)

    def __init__(self, columns: list[tuple[str, str, int]] | None = None, parent=None):
        super().__init__(parent)
        self.columns: list[tuple[str, str, int]] = columns or []
        self._rows: list[dict] = []
        self.setAlternatingRowColors(True)
        self.setSelectionBehavior(QTableWidget.SelectRows)
        self.setSelectionMode(QTableWidget.SingleSelection)
        self.setEditTriggers(QTableWidget.NoEditTriggers)
        self.setShowGrid(True)
        self.setWordWrap(False)
        self.verticalHeader().setVisible(False)
        self.verticalHeader().setDefaultSectionSize(38)
        self.horizontalHeader().setHighlightSections(False)
        self.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.horizontalHeader().setStretchLastSection(True)
        self.setSortingEnabled(True)
        self.doubleClicked.connect(self._on_double)
        if self.columns:
            self.set_columns(self.columns)

    def set_columns(self, columns: list[tuple[str, str, int]]) -> None:
        self.columns = columns
        self.setColumnCount(len(columns))
        self.setHorizontalHeaderLabels([c[1] for c in columns])
        for i, col in enumerate(columns):
            self.setColumnWidth(i, col[2])

    def load(self, rows: Iterable[dict]) -> None:
        self._rows = list(rows)
        self.setSortingEnabled(False)
        self.setRowCount(len(self._rows))
        for r, row in enumerate(self._rows):
            for c_, (key, _label, _w) in enumerate(self.columns):
                val = row.get(key, "")
                item = QTableWidgetItem("" if val is None else str(val))
                if isinstance(val, (int, float)):
                    item.setTextAlignment(Qt.AlignCenter)
                    item.setData(Qt.DisplayRole, val)
                else:
                    item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
                item.setData(Qt.UserRole, row)
                self.setItem(r, c_, item)
        self.setSortingEnabled(True)

    def rows(self) -> list[dict]:
        return self._rows

    def current_row(self) -> dict | None:
        r = self.currentRow()
        if 0 <= r < len(self._rows):
            item = self.item(r, 0)
            if item is not None:
                return item.data(Qt.UserRole)
        return None

    def _on_double(self, index) -> None:
        row = self.current_row()
        if row:
            self.rowActivated.emit(row)

    def export_data(self) -> tuple[list[str], list[list]]:
        headers = [c[1] for c in self.columns]
        data = [[row.get(c[0], "") for c in self.columns] for row in self._rows]
        return headers, data


# ----------------------------------------------------------------------------
# 表单弹窗
# ----------------------------------------------------------------------------
FIELD_TYPES = {"text", "int", "float", "date", "time", "combo", "check", "textarea", "readonly"}


class FormDialog(QDialog):
    """
    通用表单弹窗。
    fields: [{"key","label","type","options"(list[(label,value)]), "default", "min","max",
              "required","placeholder","suffix"}]
    """

    def __init__(self, parent, title: str, fields: list[dict], values: dict | None = None,
                 extra_widget: QWidget | None = None, width: int = 460):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.setMinimumWidth(width)
        self.fields = fields
        self.widgets: dict[str, QWidget] = {}
        self.result_values: dict | None = None
        values = values or {}

        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 20, 24, 18)
        outer.setSpacing(16)

        head = QLabel(title)
        head.setObjectName("H1")
        outer.addWidget(head)

        form_holder = QWidget()
        grid = QGridLayout(form_holder)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(12)
        grid.setColumnStretch(1, 1)
        for i, f in enumerate(fields):
            lb = QLabel(f["label"] + ("　*" if f.get("required") else ""))
            lb.setObjectName("Muted" if not f.get("required") else "")
            lb.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            lb.setMinimumWidth(88)
            w = self._make_widget(f, values.get(f["key"], f.get("default")))
            self.widgets[f["key"]] = w
            grid.addWidget(lb, i, 0)
            grid.addWidget(w, i, 1)
        outer.addWidget(form_holder)

        if extra_widget is not None:
            outer.addWidget(extra_widget)

        btns = QHBoxLayout()
        btns.addStretch(1)
        cancel = button("取消", "secondary", on_click=self.reject)
        ok = button("保存", "primary", icon_name="check", on_click=self._accept)
        cancel.setMinimumWidth(84)
        ok.setMinimumWidth(96)
        btns.addWidget(cancel)
        btns.addWidget(ok)
        outer.addLayout(btns)

    def _make_widget(self, f: dict, value):
        t = f.get("type", "text")
        if t == "combo":
            w = QComboBox()
            for label, val in f.get("options", []):
                w.addItem(str(label), val)
            if value is not None:
                idx = w.findData(value)
                if idx >= 0:
                    w.setCurrentIndex(idx)
                else:
                    idx = w.findText(str(value))
                    if idx >= 0:
                        w.setCurrentIndex(idx)
            if f.get("editable"):
                w.setEditable(True)
            return w
        if t == "int":
            w = QSpinBox()
            w.setRange(int(f.get("min", 0)), int(f.get("max", 999)))
            w.setValue(int(value) if value not in (None, "") else int(f.get("default") or 0))
            if f.get("suffix"):
                w.setSuffix(f["suffix"])
            return w
        if t == "float":
            w = QDoubleSpinBox()
            w.setRange(float(f.get("min", 0)), float(f.get("max", 1e6)))
            w.setDecimals(int(f.get("decimals", 1)))
            w.setValue(float(value) if value not in (None, "") else float(f.get("default") or 0))
            return w
        if t == "date":
            w = QDateEdit()
            w.setCalendarPopup(True)
            w.setDisplayFormat("yyyy-MM-dd")
            if isinstance(value, str) and value:
                w.setDate(QDate.fromString(value, "yyyy-MM-dd"))
            elif isinstance(value, QDate):
                w.setDate(value)
            else:
                w.setDate(QDate.currentDate())
            return w
        if t == "time":
            w = QTimeEdit()
            w.setDisplayFormat("HH:mm")
            if isinstance(value, str) and value:
                w.setTime(QTime.fromString(value, "HH:mm"))
            else:
                w.setTime(QTime(8, 0))
            return w
        if t == "check":
            w = QCheckBox(f.get("text", ""))
            w.setChecked(bool(value))
            return w
        if t == "textarea":
            w = QPlainTextEdit()
            w.setPlainText("" if value is None else str(value))
            w.setMaximumHeight(84)
            return w
        w = QLineEdit("" if value is None else str(value))
        if f.get("placeholder"):
            w.setPlaceholderText(f["placeholder"])
        if t == "readonly":
            w.setReadOnly(True)
        return w

    def _value_of(self, w) -> Any:
        if isinstance(w, QComboBox):
            return w.currentData() if w.currentData() is not None else w.currentText()
        if isinstance(w, QSpinBox):
            return w.value()
        if isinstance(w, QDoubleSpinBox):
            return w.value()
        if isinstance(w, QDateEdit):
            return w.date().toString("yyyy-MM-dd")
        if isinstance(w, QTimeEdit):
            return w.time().toString("HH:mm")
        if isinstance(w, QCheckBox):
            return 1 if w.isChecked() else 0
        if isinstance(w, QPlainTextEdit):
            return w.toPlainText()
        return w.text().strip()

    def values(self) -> dict:
        return {k: self._value_of(w) for k, w in self.widgets.items()}

    def _accept(self) -> None:
        vals = self.values()
        for f in self.fields:
            if f.get("required") and not str(vals.get(f["key"], "")).strip():
                Toast.show(self.window().parent() or self, f"请填写「{f['label']}」", "error")
                return
        self.result_values = vals
        self.accept()


# ----------------------------------------------------------------------------
# 提示 / 确认
# ----------------------------------------------------------------------------
class Toast(QWidget):
    """轻量提示条（右下角淡入淡出）。"""

    _active: list["Toast"] = []

    def __init__(self, parent, text: str, kind: str = "info", duration: int = 2400):
        super().__init__(parent)
        self.setObjectName("Toast" if kind == "info" else
                           ("ToastSuccess" if kind == "success" else "ToastError"))
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_StyledBackground, True)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 10, 18, 10)
        lay.setSpacing(8)
        icon_name = {"info": "info", "success": "check", "error": "close"}.get(kind, "info")
        lb_icon = QLabel()
        lb_icon.setPixmap(theme.icon(icon_name, "#FFFFFF", 16).pixmap(16, 16))
        lay.addWidget(lb_icon)
        lb = QLabel(text)
        lb.setStyleSheet("color: #FFFFFF; font-size: 13px;")
        lay.addWidget(lb)
        self.adjustSize()
        self._duration = duration
        self._effect = QGraphicsOpacityEffect(self)
        self._effect.setOpacity(0.0)
        self.setGraphicsEffect(self._effect)
        self._anim = QPropertyAnimation(self._effect, b"opacity", self)
        self._anim.setDuration(180)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)

    def _reposition(self) -> None:
        p = self.parentWidget()
        if not p:
            return
        self.adjustSize()
        self.move(int((p.width() - self.width()) / 2), p.height() - self.height() - 32)
        self.raise_()

    def show_toast(self) -> None:
        self._reposition()
        # 注意：类名方法 show() 覆盖了 QWidget.show()，这里必须显式调用父类实现
        super().show()
        self._anim.stop()
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.start()
        QTimer.singleShot(self._duration, self._fade_out)

    def _fade_out(self) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._effect.opacity())
        self._anim.setEndValue(0.0)
        try:
            self._anim.finished.disconnect()
        except Exception:
            pass
        self._anim.finished.connect(self.deleteLater)
        self._anim.start()

    @classmethod
    def show(cls, parent, text: str, kind: str = "info", duration: int = 2400) -> None:
        win = parent.window() if parent else None
        if win is None:
            return
        t = cls(win, text, kind, duration)
        cls._active.append(t)
        t.show_toast()
        # 清理引用
        QTimer.singleShot(duration + 600, lambda: cls._active.remove(t) if t in cls._active else None)


class ConfirmDialog(QDialog):
    def __init__(self, parent, title: str, text: str, danger: bool = False):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.setMinimumWidth(400)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 18)
        lay.setSpacing(14)
        h = QLabel(title)
        h.setObjectName("H1")
        lay.addWidget(h)
        body = QLabel(text)
        body.setWordWrap(True)
        lay.addWidget(body)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(button("取消", "secondary", on_click=self.reject))
        ok = button("确定", "danger" if danger else "primary", on_click=self.accept)
        ok.setMinimumWidth(88)
        row.addWidget(ok)
        lay.addLayout(row)


def confirm(parent, title: str, text: str, danger: bool = False) -> bool:
    dlg = ConfirmDialog(parent, title, text, danger)
    return dlg.exec() == QDialog.Accepted


class BusyDialog(QDialog):
    """耗时操作遮罩：进度条 + 文案（可选取消）。"""

    def __init__(self, parent, text: str = "处理中…", cancellable: bool = False):
        super().__init__(parent)
        self.setWindowTitle("请稍候")
        self.setModal(True)
        self.setFixedWidth(380)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(26, 24, 26, 20)
        lay.setSpacing(14)
        self.label = QLabel(text)
        self.label.setObjectName("H2")
        lay.addWidget(self.label)
        self.bar = QProgressBar()
        self.bar.setRange(0, 0)
        self.bar.setFixedHeight(10)
        lay.addWidget(self.bar)
        self.cancelled = False
        if cancellable:
            row = QHBoxLayout()
            row.addStretch(1)
            row.addWidget(button("取消", "secondary", on_click=self._cancel))
            lay.addLayout(row)

    def _cancel(self) -> None:
        self.cancelled = True
        self.reject()

    def set_text(self, text: str) -> None:
        self.label.setText(text)


class EmptyState(QWidget):
    """空状态占位（图标 + 说明）。"""

    def __init__(self, text: str, icon_name: str = "info", parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setAlignment(Qt.AlignCenter)
        lay.setSpacing(10)
        ico = QLabel()
        ico.setPixmap(theme.icon(icon_name, theme.c("border"), 46).pixmap(46, 46))
        ico.setAlignment(Qt.AlignCenter)
        lay.addWidget(ico)
        lb = QLabel(text)
        lb.setObjectName("Muted")
        lb.setAlignment(Qt.AlignCenter)
        lay.addWidget(lb)


def hspacer() -> QWidget:
    w = QWidget()
    w.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
    return w


# ----------------------------------------------------------------------------
# 文件对话框辅助
# ----------------------------------------------------------------------------
def ask_save_path(parent, default_name: str, filters: str = "Excel 文件 (*.xlsx)") -> str | None:
    from PySide6.QtWidgets import QFileDialog

    path, _ = QFileDialog.getSaveFileName(parent, "保存文件", default_name, filters)
    return path or None


def ask_open_path(parent, filters: str = "Excel 文件 (*.xlsx)") -> str | None:
    from PySide6.QtWidgets import QFileDialog

    path, _ = QFileDialog.getOpenFileName(parent, "选择文件", "", filters)
    return path or None


def ask_dir(parent, title: str = "选择目录") -> str | None:
    from PySide6.QtWidgets import QFileDialog

    path = QFileDialog.getExistingDirectory(parent, title)
    return path or None


def open_path(path: str | Path) -> None:
    """用系统默认程序打开文件或目录。"""
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices

    QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))


def open_dir_containing(path: str | Path) -> None:
    from pathlib import Path as _P

    p = _P(path)
    open_path(p.parent if p.is_file() else p)
