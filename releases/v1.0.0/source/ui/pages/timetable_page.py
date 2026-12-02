"""课表查看与手动调整：多维度视图、拖拽调课、强排、锁定、清空、撤销、调课日志。"""
from __future__ import annotations

import json
from collections import Counter

from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QGridLayout, QHBoxLayout,
                               QLabel, QListWidget, QMenu, QSplitter, QVBoxLayout, QWidget)

from core.domain import DAY_NAMES
from core.grid import build_grid, unplaced_lessons, week_options, week_parity_of
from core.validator import HARD, Validator
from ui import theme
from ui.pages.base import Page
from ui.pages.log_dialog import LogDialog
from ui.widgets.common import (Card, FormDialog, Table, Toast, button, confirm, divider, muted)
from ui.widgets.timetable import PoolList, TimetableGrid


class MoveDialog(QDialog):
    """精确调整：把一节课移动到指定星期/节次/教室。"""

    def __init__(self, parent, snap, entry: dict, strong: bool = False):
        super().__init__(parent)
        self.setWindowTitle("调整课程位置")
        self.setMinimumWidth(420)
        self.snap = snap
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 18)
        lay.setSpacing(14)
        head = QLabel(f"{snap.class_name(entry['class_id'])} · "
                      f"{snap.course_name(entry['course_id'])}")
        head.setObjectName("H1")
        lay.addWidget(head)
        lay.addWidget(muted(f"教师：{snap.teacher_name(entry.get('teacher_id'))}　"
                            f"当前：{DAY_NAMES[entry['day'] - 1]}第{entry['period']}节"))

        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(12)
        self.day_combo = QComboBox()
        for d in snap.days:
            self.day_combo.addItem(DAY_NAMES[d - 1], d)
        self.day_combo.setCurrentIndex(entry["day"] - 1)
        self.per_combo = QComboBox()
        for p in range(1, snap.period_count + 1):
            self.per_combo.addItem(f'{snap.period_names.get(p, f"第{p}节")}（第{p}节）', p)
        self.per_combo.setCurrentIndex(entry["period"] - 1)
        self.room_combo = QComboBox()
        for r in snap.room_candidates(entry["course_id"], entry["class_id"]):
            self.room_combo.addItem(f'{r["name"]}（{r["type"]}·{r["capacity"]}人）', r["id"])
        idx = self.room_combo.findData(entry.get("room_id"))
        if idx >= 0:
            self.room_combo.setCurrentIndex(idx)
        self.reason = QComboBox()
        self.reason.setEditable(True)
        for t in ("教师临时调整", "教室冲突", "学生诉求", "优化分布", "其他"):
            self.reason.addItem(t)
        for i, (label, w) in enumerate((("星期", self.day_combo), ("节次", self.per_combo),
                                        ("教室", self.room_combo), ("调整原因", self.reason))):
            lb = QLabel(label)
            lb.setObjectName("Muted")
            lb.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            grid.addWidget(lb, i, 0)
            grid.addWidget(w, i, 1)
        lay.addLayout(grid)

        bar = QHBoxLayout()
        bar.addStretch(1)
        bar.addWidget(button("取消", "secondary", None, self.reject))
        bar.addWidget(button("确定调整", "primary", "check", self.accept))
        lay.addLayout(bar)


class TimetablePage(Page):
    title = "课表调整"
    subtitle = "多维度查看，拖拽调课，实时冲突拦截与强排记录"

    def _readonly(self) -> bool:
        """已发布版本视为锁定：禁止拖拽、强排、清空等一切课表改动。"""
        ver = self.ctx.version()
        if ver and ver.get("status") == "published":
            Toast.show(self, "已发布版本已锁定，请在「发布与版本」中新建草稿后再调整", "error")
            return True
        return False

    def build(self) -> None:
        self._busy = False
        self.current_week = 0
        self._preview_cache: dict | None = None

        # ---------------- 工具栏 ----------------
        bar_card = Card()
        bar_card.body().setContentsMargins(14, 10, 14, 10)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.mode_combo = QComboBox()
        self.mode_combo.addItem("班级课表", "class")
        self.mode_combo.addItem("教师课表", "teacher")
        self.mode_combo.addItem("教室课表", "room")
        self.mode_combo.setFixedWidth(110)
        self.mode_combo.currentIndexChanged.connect(self._on_mode_change)
        self.target_combo = QComboBox()
        self.target_combo.setMinimumWidth(180)
        self.target_combo.currentIndexChanged.connect(lambda _: self.refresh(keep_week=True))
        self.week_combo = QComboBox()
        self.week_combo.setFixedWidth(140)
        self.week_combo.currentIndexChanged.connect(self._on_week_change)

        row.addWidget(QLabel("维度"))
        row.addWidget(self.mode_combo)
        row.addWidget(self.target_combo)
        row.addWidget(self.week_combo)
        row.addSpacing(8)
        self.cb_teacher = QCheckBox("教师")
        self.cb_room = QCheckBox("教室")
        self.cb_class = QCheckBox("班级")
        self.cb_teacher.setChecked(self.ctx.db.get_setting("show_teacher", "1") == "1")
        self.cb_room.setChecked(self.ctx.db.get_setting("show_room", "1") == "1")
        self.cb_class.setChecked(self.ctx.db.get_setting("show_class", "0") == "1")
        for cb in (self.cb_teacher, self.cb_room, self.cb_class):
            cb.stateChanged.connect(self._refresh_grid)
            row.addWidget(cb)
        row.addStretch(1)
        self.cb_strong = QCheckBox("强排模式")
        self.cb_strong.setToolTip("勾选后允许在冲突位置放置课程，并写入警告日志")
        self.cb_strong.setStyleSheet(f"color: {theme.c('danger')};")
        row.addWidget(self.cb_strong)
        row.addWidget(button("调课日志", "secondary", "file", self.show_logs))
        row.addWidget(button("撤销", "secondary", "undo", self.undo))
        row.addWidget(button("锁定整表", "secondary", "lock", self.lock_scope))
        row.addWidget(button("清空", "danger", "trash", self.clear_scope))
        row.addWidget(button("刷新", "primary", "refresh", lambda: self.refresh()))
        bar_card.add_layout(row)
        self.root.addWidget(bar_card)

        # ---------------- 主体 ----------------
        split = QSplitter(Qt.Horizontal)
        split.setChildrenCollapsible(False)

        pool_card = Card("待排课程池", "拖拽到右侧课表")
        self.pool_hint = muted("")
        pool_card.add(self.pool_hint)
        self.pool = PoolList()
        self.pool.lessonDoubleClicked.connect(self._pool_double_click)
        pool_card.add(self.pool, 1)
        pool_card.add(muted("提示：从池中拖入空位即可排课；双击可快速放置到第一个空位。"))
        split.addWidget(pool_card)

        grid_card = Card()
        gh = QHBoxLayout()
        self.grid_title = QLabel("课表")
        self.grid_title.setObjectName("H1")
        gh.addWidget(self.grid_title)
        gh.addStretch(1)
        self.grid_stat = QLabel("")
        self.grid_stat.setObjectName("Muted")
        gh.addWidget(self.grid_stat)
        grid_card.add_layout(gh)
        self.grid = TimetableGrid()
        self.grid.dropRequested.connect(self._on_drop)
        self.grid.entryDoubleClicked.connect(self._on_entry_double)
        self.grid.cellContextRequested.connect(self._on_context)
        self.grid.hoverPreview.connect(self._on_hover)
        grid_card.add(self.grid, 1)
        legend = QHBoxLayout()
        legend.setSpacing(12)
        for text, color in (("已排课程", theme.c("primary")), ("冲突单元格", "#E5484D"),
                            ("锁定 🔒 / 强排 强", theme.c("warn"))):
            lb = QLabel("■ " + text)
            lb.setStyleSheet(f"color: {color}; font-size: 11px;")
            legend.addWidget(lb)
        legend.addStretch(1)
        legend.addWidget(muted("拖拽可互换 · 右键锁定/取消排课"))
        grid_card.add_layout(legend)
        split.addWidget(grid_card)
        split.setSizes([300, 900])
        self.root.addWidget(split, 1)

        self.refresh()

    # ------------------------------------------------------------------
    # 刷新
    # ------------------------------------------------------------------
    def _on_mode_change(self) -> None:
        self._fill_targets()
        self.refresh()

    def _on_week_change(self) -> None:
        self.current_week = self.week_combo.currentData() or 0
        self._refresh_grid()

    def _fill_weeks(self) -> None:
        self.week_combo.blockSignals(True)
        self.week_combo.clear()
        term = self.ctx.term() or {}
        cycle = int(term.get("week_cycle") or 1)
        for label, value in week_options(term):
            self.week_combo.addItem(label, value)
        if cycle >= 2:
            weeks = int(term.get("weeks") or 20)
            for w in range(1, min(weeks, 20) + 1):
                parity = week_parity_of(w, cycle)
                tag = ("单周" if parity == 1 else "双周") if cycle == 2 else f"循环{parity}"
                self.week_combo.addItem(f"第 {w} 周（{tag}）", parity)
        self.week_combo.blockSignals(False)
        self.week_combo.setCurrentIndex(0)

    def _fill_targets(self) -> None:
        snap = self.ctx.snapshot()
        mode = self.mode_combo.currentData()
        self.target_combo.blockSignals(True)
        self.target_combo.clear()
        if mode == "class":
            for c in snap.classes.values():
                self.target_combo.addItem(c["name"], c["id"])
        elif mode == "teacher":
            for t in snap.teachers.values():
                self.target_combo.addItem(f'{t["name"]}（{t["subject"] or "—"}）', t["id"])
        else:
            for r in snap.rooms.values():
                self.target_combo.addItem(f'{r["name"]}（{r["type"]}）', r["id"])
        self.target_combo.blockSignals(False)

    def refresh(self, keep_week: bool = False) -> None:
        self._fill_targets()
        if not keep_week:
            self._fill_weeks()
            self.current_week = 0
        self._refresh_grid()

    def _refresh_grid(self) -> None:
        snap = self.ctx.snapshot()
        mode = self.mode_combo.currentData()
        target = self.target_combo.currentData()
        vid = self.ctx.current_version_id
        entries = self.ctx.service.entries(vid, refresh=True) if vid else []

        self.grid.setup(snap, mode)
        self.grid.show_teacher = self.cb_teacher.isChecked()
        self.grid.show_room = self.cb_room.isChecked()
        self.grid.show_class = self.cb_class.isChecked()
        grid = build_grid(snap, entries, mode, target, self.current_week)

        conflicts = Validator(snap).validate(entries) if entries else []
        conflict_cells: set[tuple[int, int]] = set()
        key = {"class": "class_id", "teacher": "teacher_id", "room": "room_id"}[mode]
        for c in conflicts:
            if c["level"] != HARD or not c.get("day") or not c.get("period"):
                continue
            ids = c.get("entry_ids") or []
            for e in entries:
                if e.get("id") in ids and e.get(key) == target:
                    conflict_cells.add((e["day"], e["period"]))
                    break
        self.grid.set_entries(grid, conflict_cells)

        # 标题与统计
        label = self.target_combo.currentText() or "—"
        week_text = self.week_combo.currentText()
        self.grid_title.setText(f"{label} · {week_text}")
        total_cells = len(snap.days) * snap.period_count
        used = len([1 for v in grid.values() if v])
        hard_here = len(conflict_cells)
        self.grid_stat.setText(
            f"已排 {used}/{total_cells} 个时段"
            + (f"　冲突 {hard_here} 处" if hard_here else "")
            + f"　版本 #{vid}" if vid else "　尚未生成课表")

        # 待排池
        if mode == "room":
            self.pool.clear()
            self.pool_hint.setText("教室维度由系统按类型自动匹配，不支持从池中拖入。"
                                   "可拖拽单元格互换两节课。")
            self.pool.setEnabled(False)
        else:
            self.pool.setEnabled(True)
            lessons = unplaced_lessons(snap, entries, mode, target)
            self.pool.load(lessons, snap)
            total_left = sum(x["left"] for x in lessons)
            self.pool_hint.setText(
                f"共 {len(lessons)} 条计划、{total_left} 节待排" if lessons else "✓ 所有计划课时均已排入")

    # ------------------------------------------------------------------
    # 拖拽放置
    # ------------------------------------------------------------------
    def _probe_conflicts(self, probe: dict) -> list[dict]:
        snap = self.ctx.snapshot()
        entries = self.ctx.service.entries(self.ctx.current_version_id, refresh=True)
        conflicts = Validator(snap).entry_conflicts(entries, probe)
        return [c for c in conflicts if c["type"] != "课时数不守恒"]

    def _pick_room(self, course_id: int, class_id: int, day: int, period: int,
                   entries: list[dict], exclude_id=None) -> int | None:
        snap = self.ctx.snapshot()
        occ = {(e["room_id"], e["day"], e["period"]) for e in entries if e.get("id") != exclude_id}
        for r in snap.room_candidates(course_id, class_id):
            if (r["id"], day, period) not in occ:
                return r["id"]
        return None

    def _on_hover(self, day: int, period: int, payload: dict) -> None:
        """拖拽经过时实时检测冲突，提示并高亮。"""
        if not payload:
            return
        try:
            if payload.get("kind") == "entry":
                eid = payload["data"].get("entry_id")
                entry = self.ctx.db.q1("SELECT * FROM schedule_entry WHERE id=?", (eid,))
                if not entry:
                    return
                probe = dict(entry)
                probe["day"], probe["period"] = day, period
                self.grid.preview_bad = bool(self._probe_conflicts(probe))
            else:
                d = payload["data"]
                room = self._pick_room(d["course_id"], d["class_id"], day, period,
                                       self.ctx.service.entries(self.ctx.current_version_id))
                probe = {"class_id": d["class_id"], "course_id": d["course_id"],
                         "teacher_id": d.get("teacher_id"), "room_id": room,
                         "day": day, "period": period, "week_parity": 0, "id": None,
                         "plan_id": d.get("plan_id")}
                self.grid.preview_bad = bool(self._probe_conflicts(probe))
            self.grid.viewport().update()
        except Exception:
            pass

    def _on_drop(self, info: dict) -> None:
        if self._busy or self._readonly():
            return
        day, period = info["day"], info["period"]
        vid = self.ctx.current_version_id
        if not vid:
            Toast.show(self, "请先生成课表版本", "error")
            return
        snap = self.ctx.snapshot()
        entries = self.ctx.service.entries(vid, refresh=True)
        strong = self.cb_strong.isChecked()

        if info["kind"] == "entry":
            eid = info["payload"].get("entry_id")
            src = self.ctx.db.q1("SELECT * FROM schedule_entry WHERE id=?", (eid,))
            if not src:
                return
            if src["locked"]:
                Toast.show(self, "该课程已锁定，请先解锁", "error")
                return
            if src["day"] == day and src["period"] == period:
                return
            target_entries = [e for e in entries if e["day"] == day and e["period"] == period]
            other = next((e for e in target_entries if e["id"] != eid), None)

            self._busy = True
            try:
                if other:
                    if other["locked"]:
                        Toast.show(self, "目标位置的课程已锁定", "error")
                        return
                    conflicts = self.ctx.service.swap_entries(vid, eid, other["id"], strong)
                else:
                    room = src["room_id"]
                    if self.mode_combo.currentData() != "room":
                        new_room = self._pick_room(src["course_id"], src["class_id"], day, period,
                                                   entries, exclude_id=eid)
                        if new_room:
                            room = new_room
                    conflicts = self.ctx.service.move_entry(vid, eid, day, period, room, strong,
                                                           reason="拖拽移动")
                if conflicts and not strong:
                    self.ctx.service.undo()
                    self._show_conflict("放置被拦截", conflicts)
                elif conflicts:
                    Toast.show(self, f"强排完成，已记录 {len(conflicts)} 条警告", "info")
                else:
                    Toast.show(self, "调课成功", "success")
            finally:
                self._busy = False
            self._refresh_grid()
            self.ctx.notify_timetable()
            return

        # 从待排池拖入
        d = info["payload"]
        room = (self.target_combo.currentData() if self.mode_combo.currentData() == "room"
                else self._pick_room(d["course_id"], d["class_id"], day, period, entries))
        if room is None:
            # 尝试保留为空教室（强排模式允许）
            if not strong:
                Toast.show(self, "该时段没有匹配的空闲教室，请开启强排模式或更换时段", "error")
                return
        probe = {"class_id": d["class_id"], "course_id": d["course_id"],
                 "teacher_id": d.get("teacher_id"), "room_id": room, "day": day, "period": period,
                 "week_parity": self.current_week, "id": None, "plan_id": d.get("plan_id")}
        conflicts = self._probe_conflicts(probe)
        if conflicts and not strong:
            self._show_conflict("该位置存在冲突，已阻止放置", conflicts,
                                "如需强制放置，请勾选工具栏右侧「强排模式」。")
            return
        new_id, _ = self.ctx.service.add_entry(
            vid, d.get("plan_id"), d["class_id"], d["course_id"], d.get("teacher_id"),
            room, day, period, strong=strong, reason="待排池拖入",
            week_parity=self.current_week)
        if conflicts:
            Toast.show(self, f"强排完成，已记录 {len(conflicts)} 条警告", "info")
        else:
            Toast.show(self, "已排入课表", "success")
        self._refresh_grid()
        self.ctx.notify_timetable()

    def _show_conflict(self, title: str, conflicts: list[dict], hint: str = "") -> None:
        msg = "\n".join(f"· {c['message']}" for c in conflicts[:6])
        if len(conflicts) > 6:
            msg += f"\n… 共 {len(conflicts)} 条"
        dlg = QDialog(self)
        dlg.setWindowTitle(title)
        dlg.setMinimumWidth(520)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(24, 20, 24, 18)
        lay.setSpacing(12)
        h = QLabel(title)
        h.setObjectName("H1")
        h.setStyleSheet(f"color: {theme.c('danger')};")
        lay.addWidget(h)
        body = QLabel(msg)
        body.setWordWrap(True)
        lay.addWidget(body)
        if hint:
            lay.addWidget(muted(hint))
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(button("知道了", "primary", None, dlg.accept))
        lay.addLayout(row)
        dlg.exec()

    def _on_entry_double(self, entry: dict) -> None:
        if self._readonly():
            return
        if entry.get("locked"):
            Toast.show(self, "该课程已锁定，无法调整", "error")
            return
        dlg = MoveDialog(self, self.ctx.snapshot(), entry, self.cb_strong.isChecked())
        if not dlg.exec():
            return
        day = dlg.day_combo.currentData()
        per = dlg.per_combo.currentData()
        room = dlg.room_combo.currentData()
        strong = self.cb_strong.isChecked()
        conflicts = self.ctx.service.move_entry(
            self.ctx.current_version_id, entry["id"], day, per, room, strong,
            reason=dlg.reason.currentText())
        if conflicts and not strong:
            self.ctx.service.undo()
            self._show_conflict("调整被拦截", conflicts, "可勾选「强排模式」后重试。")
        elif conflicts:
            Toast.show(self, f"强排成功，已记录 {len(conflicts)} 条警告", "info")
        else:
            Toast.show(self, "调整成功", "success")
        self._refresh_grid()
        self.ctx.notify_timetable()

    # ------------------------------------------------------------------
    def _on_context(self, pos: QPoint, entry: dict) -> None:
        if not entry:
            return
        menu = QMenu(self)
        act_lock = menu.addAction("解锁此课" if entry.get("locked") else "锁定此课")
        act_move = menu.addAction("调整位置…")
        act_del = menu.addAction("取消排课")
        act_week = menu.addAction("标记为当前周次" if self.current_week else "标记为每周")
        menu.addSeparator()
        act_log = menu.addAction("查看调课日志")
        chosen = menu.exec(self.grid.viewport().mapToGlobal(pos))
        if chosen in (act_lock, act_move, act_del, act_week) and self._readonly():
            return
        if chosen == act_lock:
            self.ctx.service.toggle_lock(self.ctx.current_version_id, entry["id"])
            self._refresh_grid()
            Toast.show(self, "已更新锁定状态", "success")
        elif chosen == act_move:
            self._on_entry_double(entry)
        elif chosen == act_del:
            if entry.get("locked"):
                Toast.show(self, "该课程已锁定，无法取消", "error")
                return
            if confirm(self, "取消排课",
                       f"确定把「{self.ctx.snapshot().course_name(entry['course_id'])}」"
                       f"从课表中移除吗？", danger=True):
                self.ctx.service.delete_entry(self.ctx.current_version_id, entry["id"])
                self._refresh_grid()
                self.ctx.notify_timetable()
                Toast.show(self, "已取消排课，可点击撤销恢复", "success")
        elif chosen == act_week:
            self.ctx.service.set_entry_week(
                self.ctx.current_version_id, entry["id"], self.current_week)
            self._refresh_grid()
            self.ctx.notify_timetable()
            Toast.show(self, "周次标记已更新", "success")
        elif chosen == act_log:
            self.show_logs()

    def _pool_double_click(self, lesson: dict) -> None:
        if not lesson or self._readonly():
            return
        snap = self.ctx.snapshot()
        entries = self.ctx.service.entries(self.ctx.current_version_id, refresh=True)
        for day in snap.days:
            for per in range(1, snap.period_count + 1):
                room = self._pick_room(lesson["course_id"], lesson["class_id"], day, per, entries)
                probe = {"class_id": lesson["class_id"], "course_id": lesson["course_id"],
                         "teacher_id": lesson.get("teacher_id"), "room_id": room,
                         "day": day, "period": per, "week_parity": self.current_week,
                         "id": None, "plan_id": lesson.get("plan_id")}
                if room and not self._probe_conflicts(probe):
                    self.ctx.service.add_entry(
                        self.ctx.current_version_id, lesson.get("plan_id"), lesson["class_id"],
                        lesson["course_id"], lesson.get("teacher_id"), room, day, per,
                        reason="快速排入首个可用时段", week_parity=self.current_week)
                    self._refresh_grid()
                    self.ctx.notify_timetable()
                    Toast.show(self, f"已排入 {DAY_NAMES[day - 1]}第{per}节", "success")
                    return
        Toast.show(self, "没有找到可用时段，请开启强排模式手动放置", "error")

    # ------------------------------------------------------------------
    def undo(self) -> None:
        if self._readonly():
            return
        if self.ctx.service.undo():
            self._refresh_grid()
            self.ctx.notify_timetable()
            Toast.show(self, "已撤销上一步操作", "success")
        else:
            Toast.show(self, "没有可撤销的操作", "error")

    def clear_scope(self) -> None:
        vid = self.ctx.current_version_id
        if not vid or self._readonly():
            return
        mode = self.mode_combo.currentData()
        target = self.target_combo.currentData()
        label = self.target_combo.currentText()
        if not confirm(self, "一键清空",
                       f"确定清空「{label}」的全部课程吗？可通过「撤销」恢复。", danger=True):
            return
        n = self.ctx.service.clear_scope(vid, mode, target)
        self._refresh_grid()
        self.ctx.notify_timetable()
        Toast.show(self, f"已清空 {n} 节课程，可撤销", "success")

    def lock_scope(self) -> None:
        vid = self.ctx.current_version_id
        if not vid or self._readonly():
            return
        mode = self.mode_combo.currentData()
        target = self.target_combo.currentData()
        n = self.ctx.service.lock_scope(vid, mode, target, True)
        self._refresh_grid()
        Toast.show(self, f"已锁定 {n} 节课程，防止被排课覆盖", "success")

    def show_logs(self) -> None:
        LogDialog(self, self.ctx, self.ctx.current_version_id).exec()
