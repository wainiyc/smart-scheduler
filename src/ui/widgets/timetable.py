"""
课表网格控件（可拖拽调课）+ 待排课程池。

* TimetableGrid：横轴星期、纵轴节次；单元格显示课程/教师/教室（显示项可配置）；
  支持从待排池拖入、课表内拖拽互换；冲突单元格红色边框 + 浅红底。
* PoolList：待排课程池，可拖拽。
"""
from __future__ import annotations

import json

from PySide6.QtCore import QByteArray, QMimeData, QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QDrag, QFont, QFontMetrics, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QHeaderView, QListWidget,
                               QListWidgetItem, QStyledItemDelegate, QTableWidget,
                               QTableWidgetItem)

from core.domain import DataSnapshot
from ui import theme

MIME_ENTRY = "application/x-smartscheduler-entry"
MIME_POOL = "application/x-smartscheduler-pool"


def _tint(hex_color: str, ratio: float = 0.86, dark: bool = False) -> QColor:
    col = QColor(hex_color)
    if not col.isValid():
        col = QColor("#5B8FF9")
    if dark:
        base = QColor("#1E232B")
        mix = lambda v, b: int(b + (v - b) * (1 - ratio))
        return QColor(mix(col.red(), base.red()), mix(col.green(), base.green()),
                      mix(col.blue(), base.blue()))
    mix = lambda v: int(v + (255 - v) * ratio)
    return QColor(mix(col.red()), mix(col.green()), mix(col.blue()))


class ScheduleDelegate(QStyledItemDelegate):
    """负责绘制课表单元格的圆角卡片样式。"""

    def __init__(self, view: "TimetableGrid"):
        super().__init__(view)
        self.view = view

    def paint(self, painter: QPainter, option, index) -> None:
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        rect = option.rect.adjusted(3, 3, -3, -3)
        row, col = index.row(), index.column()
        dark = theme.is_dark()

        # 节次列
        if col == 0:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QBrush(QColor(theme.c("header")) if not dark else QColor("#20303F")))
            painter.drawRoundedRect(rect, 6, 6)
            per = row + 1
            name = self.view.period_names.get(per, f"第{per}节")
            st, et = self.view.period_times.get(per, ("", ""))
            painter.setPen(QColor("#FFFFFF"))
            f = QFont(option.font)
            f.setPointSizeF(8.6)
            f.setBold(True)
            painter.setFont(f)
            painter.drawText(rect.adjusted(3, 5, -3, -rect.height() // 2 + 2),
                             Qt.AlignHCenter | Qt.AlignVCenter, name)
            f.setBold(False)
            f.setPointSizeF(6.9)
            painter.setFont(f)
            painter.setPen(QColor(226, 234, 245, 215))
            painter.drawText(rect.adjusted(1, rect.height() // 2 - 5, -1, -5),
                             Qt.AlignHCenter | Qt.AlignVCenter, f"{st}-{et}")
            painter.restore()
            return

        day = self.view.days[col - 1]
        per = row + 1
        entries = self.view.cell_entries(day, per)
        entry = entries[0] if entries else None
        hovered = self.view.hover_cell == (day, per)
        selected = self.view.current_entry and entry and \
            self.view.current_entry.get("id") == entry.get("id")

        if entry is None:
            fill = QColor(theme.c("grid_empty"))
            border = QPen(QColor(theme.c("border")), 1, Qt.DashLine)
            tip = ""
            if hovered:
                if self.view.preview_bad:
                    fill = QColor("#FFF1F0" if not dark else "#3A2224")
                    border = QPen(QColor("#E5484D"), 1.8)
                    tip = "存在冲突，无法放置"
                else:
                    fill = QColor("#EAF7EE" if not dark else "#20342A")
                    border = QPen(QColor("#2FA84F"), 1.6)
                    tip = "可放置"
            painter.setPen(border)
            painter.setBrush(QBrush(fill))
            painter.drawRoundedRect(rect, 8, 8)
            if tip:
                painter.setPen(QColor("#C0392B" if self.view.preview_bad else "#2FA84F"))
                f = QFont(option.font)
                f.setPointSizeF(8.4)
                painter.setFont(f)
                painter.drawText(rect, Qt.AlignCenter, tip)
            painter.restore()
            return

        color = QColor(self.view.snap.course_color(entry["course_id"]))
        conflict = (day, per) in self.view.conflict_cells
        strong = bool(entry.get("strong"))
        bg = _tint(color.name(), 0.86, dark)

        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(bg))
        painter.drawRoundedRect(rect, 8, 8)
        # 左侧色条
        bar = QRect(rect.left(), rect.top() + 6, 3, rect.height() - 12)
        painter.setBrush(QBrush(color))
        painter.drawRoundedRect(bar, 1.5, 1.5)

        if conflict:
            painter.setBrush(Qt.NoBrush)
            painter.setPen(QPen(QColor("#E5484D"), 1.8))
            painter.drawRoundedRect(rect, 8, 8)
        elif selected:
            painter.setBrush(Qt.NoBrush)
            painter.setPen(QPen(color, 1.8))
            painter.drawRoundedRect(rect, 8, 8)
        elif hovered:
            painter.setBrush(Qt.NoBrush)
            painter.setPen(QPen(QColor(theme.c("primary")), 1.2, Qt.DashLine))
            painter.drawRoundedRect(rect, 8, 8)

        text_color = QColor("#FFFFFF") if entry.get("text_light") else QColor(
            "#1F2937" if not dark else "#E6EAF2")
        if conflict:
            text_color = QColor("#C0392B" if not dark else "#FF9C9C")

        # 第一行：课程名 + 标记
        inner = rect.adjusted(9, 5, -6, -4)
        f = QFont(option.font)
        f.setPointSizeF(9.2)
        f.setBold(True)
        painter.setFont(f)
        name = self.view.snap.course_name(entry["course_id"])
        badges = ""
        if entry.get("locked"):
            badges += " 🔒"
        if strong:
            badges += " 强"
        fm = QFontMetrics(f)
        name_txt = fm.elidedText(name + badges, Qt.ElideRight, inner.width())
        painter.setPen(text_color)
        painter.drawText(QRect(inner.left(), inner.top(), inner.width(), 17),
                         Qt.AlignLeft | Qt.AlignVCenter, name_txt)

        # 第二行：教师 / 教室 / 班级
        f2 = QFont(option.font)
        f2.setPointSizeF(7.8)
        f2.setBold(False)
        painter.setFont(f2)
        sec = QColor(text_color)
        sec.setAlpha(200)
        painter.setPen(sec)
        lines = []
        if self.view.mode != "teacher" and self.view.show_teacher:
            lines.append(self.view.snap.teacher_name(entry.get("teacher_id")))
        if self.view.mode != "room" and self.view.show_room:
            lines.append(self.view.snap.room_name(entry.get("room_id")))
        if self.view.mode != "class" and self.view.show_class:
            lines.append(self.view.snap.class_name(entry["class_id"]))
        if len(entries) > 1:
            lines.append(f"+{len(entries) - 1} 节")
        fm2 = QFontMetrics(f2)
        txt = fm2.elidedText(" · ".join([x for x in lines if x]), Qt.ElideRight, inner.width())
        painter.drawText(QRect(inner.left(), inner.top() + 17, inner.width(), 15),
                         Qt.AlignLeft | Qt.AlignVCenter, txt)
        painter.restore()

    def sizeHint(self, option, index) -> QSize:
        return QSize(option.rect.width(), 68)


class TimetableGrid(QTableWidget):
    """课表网格：支持拖拽调课、实时冲突提示。"""

    dropRequested = Signal(dict)        # {"mime":..., "payload":..., "day":..., "period":...}
    entryDoubleClicked = Signal(dict)
    cellContextRequested = Signal(QPoint, dict)
    hoverPreview = Signal(int, int, dict)   # 拖拽经过某单元格（实时冲突检测）

    def __init__(self, parent=None):
        super().__init__(parent)
        self.snap: DataSnapshot | None = None
        self.mode = "class"
        self.days: list[int] = [1, 2, 3, 4, 5]
        self.period_names: dict[int, str] = {}
        self.period_times: dict[int, tuple[str, str]] = {}
        self.show_teacher = True
        self.show_room = True
        self.show_class = False
        self._cells: dict[tuple[int, int], list[dict]] = {}
        self.conflict_cells: set[tuple[int, int]] = set()
        self.hover_cell: tuple[int, int] | None = None
        self.preview_bad = False
        self._last_preview_cell: tuple[int, int] | None = None
        self.current_entry: dict | None = None
        self._press_pos: QPoint | None = None
        self._drag_source: tuple[int, int] | None = None

        self.setItemDelegate(ScheduleDelegate(self))
        self.setShowGrid(False)
        self.setSelectionMode(QAbstractItemView.NoSelection)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(False)
        self.setDragDropMode(QAbstractItemView.DragDrop)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.horizontalHeader().setVisible(True)
        self.verticalHeader().setVisible(False)
        self.setFocusPolicy(Qt.StrongFocus)
        self.doubleClicked.connect(self._on_double)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self._on_context)

    # ------------------------------------------------------------------
    def setup(self, snap: DataSnapshot, mode: str) -> None:
        self.snap = snap
        self.mode = mode
        self.days = list(snap.days)
        self.period_names = snap.period_names
        self.period_times = snap.period_times
        self.setColumnCount(len(self.days) + 1)
        self.setRowCount(snap.period_count)
        heads = ["节次"] + [["周一", "周二", "周三", "周四", "周五", "周六", "周日"][d - 1]
                            for d in self.days]
        self.setHorizontalHeaderLabels(heads)
        self.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.setColumnWidth(0, 76)
        for c in range(1, len(self.days) + 1):
            self.horizontalHeader().setSectionResizeMode(c, QHeaderView.ResizeMode.Stretch)
        for r in range(snap.period_count):
            self.setRowHeight(r, 68)
            item = QTableWidgetItem("")
            item.setFlags(Qt.ItemIsEnabled)
            self.setItem(r, 0, item)
            for c in range(1, len(self.days) + 1):
                it = QTableWidgetItem("")
                it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                self.setItem(r, c, it)
        self.horizontalHeader().setFixedHeight(38)

    def set_entries(self, grid: dict[tuple[int, int], list[dict]],
                    conflicts: set[tuple[int, int]] | None = None) -> None:
        self._cells = grid
        self.conflict_cells = conflicts or set()
        self.viewport().update()

    def cell_entries(self, day: int, period: int) -> list[dict]:
        return self._cells.get((day, period), [])

    def entry_at_cell(self, row: int, col: int) -> dict | None:
        if col <= 0 or self.snap is None:
            return None
        day = self.days[col - 1]
        lst = self.cell_entries(day, row + 1)
        return lst[0] if lst else None

    def cell_from_pos(self, pos: QPoint) -> tuple[int, int] | None:
        idx = self.indexAt(pos)
        if not idx.isValid() or idx.column() <= 0:
            return None
        return self.days[idx.column() - 1], idx.row() + 1

    # ------------------------------------------------------------------
    # 拖拽
    # ------------------------------------------------------------------
    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self._press_pos = event.pos()
            idx = self.indexAt(event.pos())
            if idx.isValid():
                self.current_entry = self.entry_at_cell(idx.row(), idx.column())
                self.viewport().update()
        super().mousePressEvent(event)
        idx = self.indexAt(event.pos())
        if idx.isValid() and idx.column() > 0:
            self.current_entry = self.entry_at_cell(idx.row(), idx.column())
            self.viewport().update()

    def mouseMoveEvent(self, event) -> None:
        if event.buttons() & Qt.LeftButton and self._press_pos is not None:
            if (event.pos() - self._press_pos).manhattanLength() > QApplication.startDragDistance():
                self.startDrag(Qt.MoveAction)
                self._press_pos = None
                return
        super().mouseMoveEvent(event)

    def startDrag(self, supported_actions) -> None:
        idx = self.indexAt(self._press_pos) if self._press_pos else self.currentIndex()
        if not idx.isValid() or idx.column() <= 0:
            return
        entry = self.entry_at_cell(idx.row(), idx.column())
        if not entry:
            return
        mime = QMimeData()
        payload = {"entry_id": entry.get("id")}
        mime.setData(MIME_ENTRY, QByteArray(json.dumps(payload).encode("utf-8")))
        drag = QDrag(self)
        drag.setMimeData(mime)
        rect = self.visualRect(idx)
        pix = self.viewport().grab(rect)
        drag.setPixmap(pix.scaled(int(rect.width() * 0.9), int(rect.height() * 0.9),
                                  Qt.KeepAspectRatio, Qt.SmoothTransformation))
        drag.setHotSpot(QPoint(20, 18))
        drag.exec(Qt.MoveAction)
        self.hover_cell = None
        self.viewport().update()

    def dragEnterEvent(self, event) -> None:
        md = event.mimeData()
        if md.hasFormat(MIME_ENTRY) or md.hasFormat(MIME_POOL):
            event.setDropAction(Qt.MoveAction)
            event.accept()
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:
        cell = self.cell_from_pos(event.pos())
        if cell:
            self.hover_cell = cell
            if cell != self._last_preview_cell:
                self._last_preview_cell = cell
                self.preview_bad = False
                payload = {}
                try:
                    md = event.mimeData()
                    if md.hasFormat(MIME_ENTRY):
                        payload = {"kind": "entry",
                                   "data": json.loads(bytes(md.data(MIME_ENTRY)).decode("utf-8"))}
                    elif md.hasFormat(MIME_POOL):
                        payload = {"kind": "pool",
                                   "data": json.loads(bytes(md.data(MIME_POOL)).decode("utf-8"))}
                except Exception:
                    payload = {}
                self.hoverPreview.emit(cell[0], cell[1], payload)
            self.viewport().update()
            event.setDropAction(Qt.MoveAction)
            event.accept()
        else:
            self.hover_cell = None
            self._last_preview_cell = None
            self.viewport().update()
            event.ignore()

    def dragLeaveEvent(self, event) -> None:
        self.hover_cell = None
        self._last_preview_cell = None
        self.preview_bad = False
        self.viewport().update()
        super().dragLeaveEvent(event)

    def dropEvent(self, event) -> None:
        cell = self.cell_from_pos(event.pos())
        self.hover_cell = None
        self.viewport().update()
        if not cell:
            event.ignore()
            return
        md = event.mimeData()
        day, period = cell
        if md.hasFormat(MIME_ENTRY):
            data = json.loads(bytes(md.data(MIME_ENTRY)).decode("utf-8"))
            self.dropRequested.emit({"kind": "entry", "payload": data,
                                     "day": day, "period": period})
        elif md.hasFormat(MIME_POOL):
            data = json.loads(bytes(md.data(MIME_POOL)).decode("utf-8"))
            self.dropRequested.emit({"kind": "pool", "payload": data,
                                     "day": day, "period": period})
        event.setDropAction(Qt.MoveAction)
        event.accept()

    # ------------------------------------------------------------------
    def _on_double(self, index) -> None:
        entry = self.entry_at_cell(index.row(), index.column())
        if entry:
            self.entryDoubleClicked.emit(entry)

    def _on_context(self, pos: QPoint) -> None:
        idx = self.indexAt(pos)
        entry = self.entry_at_cell(idx.row(), idx.column()) if idx.isValid() else None
        self.cellContextRequested.emit(pos, entry or {})


class PoolList(QListWidget):
    """待排课程池（可拖拽到课表）。"""

    lessonDoubleClicked = Signal(dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setDragEnabled(True)
        self.setDragDropMode(QAbstractItemView.DragOnly)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setSpacing(6)
        self.setWordWrap(True)
        self._press_pos: QPoint | None = None
        self.itemDoubleClicked.connect(
            lambda it: self.lessonDoubleClicked.emit(it.data(Qt.UserRole) or {}))

    def load(self, lessons: list[dict], snap: DataSnapshot) -> None:
        self.clear()
        for ls in lessons:
            txt = (f"{ls['course_name']}　{ls['left']}/{ls['need']} 节\n"
                   f"{ls['class_name']}"
                   + (f" · {ls['teacher_name']}" if ls.get("teacher_name") else "")
                   + "　剩余待排")
            item = QListWidgetItem(txt)
            item.setData(Qt.UserRole, ls)
            col = QColor(ls.get("color") or "#5B8FF9")
            item.setForeground(QColor(theme.c("text")))
            f = item.font()
            f.setPointSizeF(9)
            item.setFont(f)
            item.setSizeHint(QSize(0, 56))
            item.setToolTip(f"{ls['class_name']} {ls['course_name']} 还需排 {ls['left']} 节")
            self.addItem(item)
            # 左侧色条用背景渐变近似
            item.setBackground(QBrush(QColor(theme.c("card"))))
            item.setData(Qt.DecorationRole,
                         theme.icon("book", col.name(), 16))

    def mousePressEvent(self, event) -> None:
        self._press_pos = event.pos()
        super().mousePressEvent(event)

    def startDrag(self, supported_actions) -> None:
        item = self.currentItem()
        if not item:
            return
        data = item.data(Qt.UserRole)
        if not data:
            return
        mime = QMimeData()
        payload = {k: data.get(k) for k in ("plan_id", "class_id", "course_id", "teacher_id")}
        mime.setData(MIME_POOL, QByteArray(json.dumps(payload).encode("utf-8")))
        mime.setText(f"{data['class_name']} {data['course_name']}")
        drag = QDrag(self)
        drag.setMimeData(mime)
        rect = self.visualItemRect(item)
        drag.setPixmap(self.viewport().grab(rect))
        drag.setHotSpot(QPoint(16, 16))
        drag.exec(Qt.CopyAction)
