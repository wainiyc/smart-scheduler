"""课程与教室管理：课程、教室、教室类型与课程类型兼容关系配置。"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QGridLayout, QHBoxLayout, QLabel, QTabWidget,
                               QVBoxLayout, QWidget)

from core.domain import COURSE_TYPES, ROOM_TYPES
from ui import theme
from ui.pages.base import Page
from ui.widgets.common import Card, Toast, button, divider, muted
from ui.widgets.crud import CrudTab

PALETTE = ["#5B8FF9", "#3FB984", "#F6BD16", "#7262FD", "#78D3F8", "#9661BC",
           "#F6903D", "#008685", "#E8684A", "#9270CA", "#6DC8EC", "#FF9D4D"]


class CoursePage(Page):
    title = "课程与教室"
    subtitle = "课程类型、默认周课时、教室容量，以及教室类型的兼容关系"

    def build(self) -> None:
        self.tabs = QTabWidget()
        self.root.addWidget(self.tabs, 1)

        # ---------------- 课程 ----------------
        self.course_crud = CrudTab(
            self.ctx, "course",
            [("name", "课程名称", 140), ("type", "类型", 80), ("default_weekly", "默认周课时", 100),
             ("room_type_text", "指定教室类型", 120), ("color", "颜色", 90),
             ("plan_count", "教学计划数", 100), ("note", "备注", 160)],
            self._load_courses,
            lambda row: [
                {"key": "name", "label": "课程名称", "required": True},
                {"key": "type", "label": "课程类型", "type": "combo",
                 "options": [(t, t) for t in COURSE_TYPES]},
                {"key": "default_weekly", "label": "默认周课时", "type": "int", "min": 0,
                 "max": 20, "default": 2},
                {"key": "room_type", "label": "指定教室类型", "type": "combo",
                 "options": [("（按兼容关系自动匹配）", "")] + [(t, t) for t in ROOM_TYPES]},
                {"key": "color", "label": "课表颜色", "type": "combo",
                 "options": [(c, c) for c in PALETTE], "editable": True},
                {"key": "note", "label": "备注"},
            ],
            import_kind="course", search_keys=("name", "type"),
            transform=self._course_transform,
            delete_check=self._course_delete_check,
        )
        c = Card("课程", "课程类型决定可使用的教室；指定教室类型则强制匹配（如体育→操场）")
        c.add(self.course_crud)
        self.tabs.addTab(c, "课程")

        # ---------------- 教室 ----------------
        self.room_crud = CrudTab(
            self.ctx, "room",
            [("name", "教室名称", 160), ("type", "类型", 90), ("capacity", "容量", 70),
             ("building", "楼栋", 110), ("used", "已排节次", 90), ("note", "备注", 150)],
            self._load_rooms,
            lambda row: [
                {"key": "name", "label": "教室名称", "required": True},
                {"key": "type", "label": "教室类型", "type": "combo",
                 "options": [(t, t) for t in ROOM_TYPES]},
                {"key": "capacity", "label": "容纳人数", "type": "int", "min": 1, "max": 1000,
                 "default": 50},
                {"key": "building", "label": "楼栋"},
                {"key": "note", "label": "备注"},
            ],
            import_kind="room", search_keys=("name", "type", "building"),
        )
        r = Card("教室", "容量需不小于班级人数，否则排课时会提示容量不足")
        r.add(self.room_crud)
        self.tabs.addTab(r, "教室")

        # ---------------- 兼容关系 ----------------
        compat = QWidget()
        cl = QVBoxLayout(compat)
        cl.setContentsMargins(16, 16, 16, 16)
        cl.setSpacing(14)
        card = Card("教室类型 × 课程类型 兼容关系", "勾选表示该课程类型可以使用该教室类型")
        self.matrix_holder = QWidget()
        self.matrix_layout = QGridLayout(self.matrix_holder)
        self.matrix_layout.setHorizontalSpacing(18)
        self.matrix_layout.setVerticalSpacing(10)
        card.add(self.matrix_holder)
        card.addWidget(divider())
        row = QHBoxLayout()
        row.addWidget(button("全选", "ghost", None, lambda: self._check_all(True)))
        row.addWidget(button("全不选", "ghost", None, lambda: self._check_all(False)))
        row.addStretch(1)
        row.addWidget(button("恢复默认", "secondary", "refresh", self._reset_compat))
        row.addWidget(button("保存配置", "primary", "check", self._save_compat))
        card.add_layout(row)
        card.add(muted("说明：若在课程上「指定教室类型」（如体育→操场、化学→实验室），"
                       "该课程只使用指定类型教室，此表对它的约束自动放宽为显式指定。"))
        cl.addWidget(card)
        cl.addStretch(1)
        self.tabs.addTab(compat, "教室兼容关系")
        self._compat_checks: dict[tuple[str, str], QCheckBox] = {}

    # ------------------------------------------------------------------
    def refresh(self) -> None:
        self.course_crud.refresh()
        self.room_crud.refresh()
        self._build_matrix()

    def _load_courses(self):
        rows = self.ctx.db.q("SELECT * FROM course ORDER BY id")
        for r in rows:
            r["room_type_text"] = r["room_type"] or "自动匹配"
            r["plan_count"] = self.ctx.db.scalar(
                "SELECT COUNT(*) FROM teaching_plan WHERE course_id=?", (r["id"],))
        return rows

    def _load_rooms(self):
        rows = self.ctx.db.q("SELECT * FROM room ORDER BY id")
        for r in rows:
            r["used"] = self.ctx.db.scalar(
                "SELECT COUNT(*) FROM schedule_entry WHERE room_id=?", (r["id"],))
        return rows

    def _course_transform(self, values: dict, row) -> dict:
        data = dict(values)
        color = str(data.get("color") or "").strip()
        if not color.startswith("#") or len(color) not in (4, 7):
            data["color"] = PALETTE[0]
        return data

    def _course_delete_check(self, row) -> str | None:
        n = self.ctx.db.scalar("SELECT COUNT(*) FROM teaching_plan WHERE course_id=?", (row["id"],))
        if n:
            return f"该课程已被 {n} 条教学计划引用，请先删除教学计划"
        return None

    # ------------------------------------------------------------------
    def _build_matrix(self) -> None:
        while self.matrix_layout.count():
            item = self.matrix_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._compat_checks.clear()
        # 表头
        for j, rt in enumerate(ROOM_TYPES, start=1):
            lb = QLabel(rt)
            lb.setAlignment(Qt.AlignCenter)
            lb.setStyleSheet(f"color: {theme.c('muted')}; font-weight: 600;")
            self.matrix_layout.addWidget(lb, 0, j)
        current = {(r["course_type"], r["room_type"]): r["allow"]
                   for r in self.ctx.db.q("SELECT * FROM room_course_compat")}
        for i, ct in enumerate(COURSE_TYPES, start=1):
            lb = QLabel(ct)
            lb.setStyleSheet(f"color: {theme.c('text')}; font-weight: 600;")
            self.matrix_layout.addWidget(lb, i, 0)
            for j, rt in enumerate(ROOM_TYPES, start=1):
                cb = QCheckBox()
                cb.setChecked(bool(current.get((ct, rt), 0)))
                cb.setStyleSheet("margin-left: 6px;")
                holder = QWidget()
                h = QHBoxLayout(holder)
                h.setContentsMargins(0, 0, 0, 0)
                h.setAlignment(Qt.AlignCenter)
                h.addWidget(cb)
                self.matrix_layout.addWidget(holder, i, j)
                self._compat_checks[(ct, rt)] = cb

    def _check_all(self, state: bool) -> None:
        for cb in self._compat_checks.values():
            cb.setChecked(state)

    def _reset_compat(self) -> None:
        default = {"必修": {"普通": 1, "多媒体": 1, "实验室": 1, "操场": 0},
                   "选修": {"普通": 1, "多媒体": 1, "实验室": 0, "操场": 1},
                   "活动": {"普通": 1, "多媒体": 1, "实验室": 0, "操场": 1}}
        for (ct, rt), cb in self._compat_checks.items():
            cb.setChecked(bool(default.get(ct, {}).get(rt, 0)))
        Toast.show(self, "已恢复默认配置，记得点击保存", "info")

    def _save_compat(self) -> None:
        self.ctx.db.x("DELETE FROM room_course_compat")
        for (ct, rt), cb in self._compat_checks.items():
            self.ctx.db.insert("room_course_compat",
                               {"course_type": ct, "room_type": rt,
                                "allow": 1 if cb.isChecked() else 0})
        self.ctx.notify_data()
        Toast.show(self, "兼容关系已保存", "success")
