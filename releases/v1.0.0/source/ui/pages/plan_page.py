"""教学计划：班级 + 课程 + 周课时 + 任课教师（支持一班一课多师）。"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QDialog, QHBoxLayout, QLabel, QSpinBox, QVBoxLayout,
                               QWidget, QCheckBox, QScrollArea, QGridLayout)

from core import excel_io
from core.paths import export_dir
from ui import theme
from ui.pages.base import Page
from ui.widgets.common import (Card, FormDialog, Table, Toast, ask_open_path, ask_save_path,
                               button, confirm, muted)
from ui.widgets.crud import CrudTab


class TeacherAssignWidget(QWidget):
    """教师课时分配表：一名教师一行，可增删。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows: list[tuple[QComboBox, QSpinBox]] = []
        self.teacher_options: list[tuple[str, int]] = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        head = QHBoxLayout()
        h1 = QLabel("任课教师")
        h1.setObjectName("Muted")
        h1.setFixedWidth(190)
        h2 = QLabel("承担课时")
        h2.setObjectName("Muted")
        head.addWidget(h1)
        head.addWidget(h2)
        head.addStretch(1)
        lay.addLayout(head)
        self.holder = QVBoxLayout()
        self.holder.setSpacing(6)
        lay.addLayout(self.holder)
        bar = QHBoxLayout()
        bar.addWidget(button("添加教师", "secondary", "plus", self.add_row))
        bar.addStretch(1)
        self.sum_label = QLabel("合计 0 节")
        self.sum_label.setObjectName("Muted")
        bar.addWidget(self.sum_label)
        lay.addLayout(bar)
        self.target = 1

    def set_teachers(self, options: list[tuple[str, int]]) -> None:
        self.teacher_options = options

    def add_row(self, tid: int | None = None, hours: int = 1) -> None:
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(8)
        combo = QComboBox()
        combo.setFixedWidth(190)
        for label, val in self.teacher_options:
            combo.addItem(label, val)
        if tid is not None:
            idx = combo.findData(tid)
            if idx >= 0:
                combo.setCurrentIndex(idx)
        spin = QSpinBox()
        spin.setRange(0, 30)
        spin.setValue(hours)
        spin.setFixedWidth(80)
        spin.valueChanged.connect(self._update_sum)
        combo.currentIndexChanged.connect(self._update_sum)
        rm = button("移除", "ghost", "trash", None)
        h.addWidget(combo)
        h.addWidget(spin)
        h.addWidget(rm)
        h.addStretch(1)
        rm.clicked.connect(lambda: self._remove(row))
        self.holder.addWidget(row)
        self.rows.append((combo, spin))
        self._update_sum()

    def _remove(self, row: QWidget) -> None:
        match = None
        for i in range(self.holder.count()):
            w = self.holder.itemAt(i).widget()
            if w is row:
                match = i
                break
        if match is not None:
            self.holder.takeAt(match)
            row.deleteLater()
            idx = match
            if idx < len(self.rows):
                self.rows.pop(idx)
            self._update_sum()

    def _update_sum(self) -> None:
        total = sum(s.value() for _, s in self.rows)
        color = theme.c("success") if total == self.target else theme.c("danger")
        self.sum_label.setText(f"合计 {total} 节 / 计划 {self.target} 节")
        self.sum_label.setStyleSheet(f"color: {color}; font-weight: 600;")

    def set_target(self, hours: int) -> None:
        self.target = hours
        self._update_sum()

    def values(self) -> list[tuple[int, int]]:
        out = []
        for combo, spin in self.rows:
            tid = combo.currentData()
            if tid and spin.value() > 0:
                out.append((tid, spin.value()))
        return out


class PlanDialog(QDialog):
    def __init__(self, parent, ctx, row: dict | None = None):
        super().__init__(parent)
        self.ctx = ctx
        self.setWindowTitle("教学计划")
        self.setMinimumWidth(560)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 18)
        lay.setSpacing(14)
        head = QLabel("编辑教学计划" if row else "新增教学计划")
        head.setObjectName("H1")
        lay.addWidget(head)

        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(12)
        grid.setColumnStretch(1, 1)
        self.class_combo = QComboBox()
        for c in ctx.db.q("SELECT * FROM klass ORDER BY id"):
            self.class_combo.addItem(c["name"], c["id"])
        self.course_combo = QComboBox()
        for c in ctx.db.q("SELECT * FROM course ORDER BY id"):
            self.course_combo.addItem(c["name"], c["id"])
        self.hours = QSpinBox()
        self.hours.setRange(1, 30)
        self.note = QComboBox()
        self.note.setEditable(True)
        self.note.addItem("")
        for label, w in (("班级", self.class_combo), ("课程", self.course_combo),
                         ("周课时", self.hours), ("备注", self.note)):
            lb = QLabel(label)
            lb.setObjectName("Muted")
            lb.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            grid.addWidget(lb, grid.rowCount(), 0)
            grid.addWidget(w, grid.rowCount() - 1, 1)
        lay.addLayout(grid)

        self.assign = TeacherAssignWidget()
        self.assign.set_teachers([(f'{t["name"]}（{t["subject"] or "—"}）', t["id"])
                                  for t in ctx.db.q("SELECT * FROM teacher ORDER BY id")])
        lay.addWidget(QLabel("任课教师（支持多位教师分担课时）"))
        lay.addWidget(self.assign)
        self.hours.valueChanged.connect(self.assign.set_target)

        if row:
            idx = self.class_combo.findData(row["class_id"])
            if idx >= 0:
                self.class_combo.setCurrentIndex(idx)
            idx = self.course_combo.findData(row["course_id"])
            if idx >= 0:
                self.course_combo.setCurrentIndex(idx)
            self.hours.setValue(int(row["weekly_hours"] or 1))
            self.note.setCurrentText(row.get("note") or "")
            for r in ctx.db.q("SELECT * FROM plan_teacher WHERE plan_id=?", (row["id"],)):
                self.assign.add_row(r["teacher_id"], int(r["hours"] or 0))
        else:
            self.assign.add_row(None, 1)
        self.assign.set_target(self.hours.value())

        bar = QHBoxLayout()
        bar.addStretch(1)
        bar.addWidget(button("取消", "secondary", None, self.reject))
        bar.addWidget(button("保存", "primary", "check", self._ok))
        lay.addLayout(bar)
        self.result_data: dict | None = None

    def _ok(self) -> None:
        teachers = self.assign.values()
        if not teachers:
            Toast.show(self, "请至少指定一位任课教师", "error")
            return
        total = sum(h for _, h in teachers)
        weekly = self.hours.value()
        if total != weekly:
            if not confirm(self, "课时不一致",
                           f"教师承担课时合计 {total} 节，与计划周课时 {weekly} 节不一致。\n"
                           f"是否自动把差额调整到第一位教师？"):
                return
            tid, h = teachers[0]
            teachers[0] = (tid, max(1, weekly - (total - h)))
        self.result_data = {
            "class_id": self.class_combo.currentData(),
            "course_id": self.course_combo.currentData(),
            "weekly_hours": weekly,
            "note": self.note.currentText().strip(),
            "teachers": teachers,
        }
        self.accept()


class CopyPlansDialog(QDialog):
    """把某条教学计划复制到其他班级。"""

    def __init__(self, parent, ctx, plan: dict):
        super().__init__(parent)
        self.ctx = ctx
        self.plan = plan
        self.setWindowTitle("复制教学计划到其他班级")
        self.setMinimumWidth(460)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 18)
        lay.setSpacing(12)
        h = QLabel(f"将「{plan['class_name']} · {plan['course_name']}」复制到：")
        h.setObjectName("H1")
        h.setWordWrap(True)
        lay.addWidget(h)
        holder = QWidget()
        grid = QGridLayout(holder)
        self.checks: list[tuple[QCheckBox, int]] = []
        classes = [c for c in ctx.db.q("SELECT * FROM klass ORDER BY id")
                   if c["id"] != plan["class_id"]]
        for i, c in enumerate(classes):
            cb = QCheckBox(c["name"])
            grid.addWidget(cb, i // 2, i % 2)
            self.checks.append((cb, c["id"]))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(holder)
        scroll.setMinimumHeight(180)
        lay.addWidget(scroll)
        bar = QHBoxLayout()
        bar.addWidget(button("全选", "ghost", None, lambda: [cb.setChecked(True) for cb, _ in self.checks]))
        bar.addStretch(1)
        bar.addWidget(button("取消", "secondary", None, self.reject))
        bar.addWidget(button("复制", "primary", "copy", self.accept))
        lay.addLayout(bar)

    def targets(self) -> list[int]:
        return [cid for cb, cid in self.checks if cb.isChecked()]


class PlanPage(Page):
    title = "教学计划"
    subtitle = "按「班级 + 课程 + 周课时」录入，支持一位课程多位教师分担课时"

    def build(self) -> None:
        card = Card("教学计划", "自动排课的唯一依据：计划课时 = 该课程每周需排入的节数")
        self.crud = CrudTab(
            self.ctx, "teaching_plan",
            [("class_name", "班级", 140), ("course_name", "课程", 120),
             ("weekly_hours", "周课时", 80), ("teacher_text", "任课教师", 220),
             ("hours_text", "课时分配", 140), ("note", "备注", 160)],
            self._load,
            lambda row: [],  # 使用自定义弹窗
            import_kind="plan", search_keys=("class_name", "course_name", "teacher_text"),
        )
        # 替换默认按钮行为：使用自定义对话框
        self.crud._add = self._add_plan
        self.crud._edit = self._edit_plan
        self.crud._delete = self._del_plan
        self.crud.changed.connect(self.refresh)

        card.add_header_widget(button("复制到其他班级", "secondary", "copy", self._copy_plan))
        card.add_header_widget(button("按课程批量生成", "secondary", "bolt", self._batch_generate))
        card.add(self.crud)
        self.root.addWidget(card, 1)

    # ------------------------------------------------------------------
    def _load(self):
        rows = self.ctx.db.q(
            "SELECT tp.*, k.name AS class_name, c.name AS course_name FROM teaching_plan tp "
            "LEFT JOIN klass k ON k.id=tp.class_id LEFT JOIN course c ON c.id=tp.course_id "
            "ORDER BY tp.class_id, tp.id")
        for r in rows:
            pts = self.ctx.db.q(
                "SELECT pt.*, t.name FROM plan_teacher pt LEFT JOIN teacher t ON t.id=pt.teacher_id "
                "WHERE pt.plan_id=?", (r["id"],))
            r["teacher_text"] = "、".join(p["name"] or "" for p in pts)
            r["hours_text"] = "、".join(f'{p["name"]}{p["hours"]}节' for p in pts)
            r["teachers"] = pts
        return rows

    def refresh(self) -> None:
        self.crud.refresh()

    # ------------------------------------------------------------------
    def _add_plan(self) -> None:
        if not self.ctx.db.q("SELECT id FROM teacher LIMIT 1"):
            Toast.show(self, "请先在【组织与人员】中添加教师", "error")
            return
        dlg = PlanDialog(self, self.ctx)
        if dlg.exec() and dlg.result_data:
            self._save_plan(dlg.result_data)
            Toast.show(self, "教学计划已创建", "success")
            self.refresh()
            self.ctx.notify_data()

    def _edit_plan(self) -> None:
        row = self.crud.table.current_row()
        if not row:
            Toast.show(self, "请先选择一条计划", "error")
            return
        dlg = PlanDialog(self, self.ctx, row)
        if dlg.exec() and dlg.result_data:
            self._save_plan(dlg.result_data, row["id"])
            Toast.show(self, "已保存", "success")
            self.refresh()
            self.ctx.notify_data()

    def _save_plan(self, data: dict, plan_id: int | None = None) -> None:
        payload = {"term_id": self.ctx.term()["id"], "class_id": data["class_id"],
                   "course_id": data["course_id"], "weekly_hours": data["weekly_hours"],
                   "note": data["note"]}
        exist = None
        if plan_id is None:
            exist = self.ctx.db.q1(
                "SELECT id FROM teaching_plan WHERE term_id=? AND class_id=? AND course_id=?",
                (payload["term_id"], data["class_id"], data["course_id"]))
            if exist:
                Toast.show(self, "该班级已存在此课程的计划，将覆盖原记录", "info")
        pid = plan_id or (exist["id"] if exist else None)
        if pid:
            self.ctx.db.update("teaching_plan", pid, payload)
        else:
            pid = self.ctx.db.insert("teaching_plan", payload)
        self.ctx.db.x("DELETE FROM plan_teacher WHERE plan_id=?", (pid,))
        for tid, hours in data["teachers"]:
            self.ctx.db.insert("plan_teacher",
                               {"plan_id": pid, "teacher_id": tid, "hours": int(hours)})

    def _del_plan(self) -> None:
        row = self.crud.table.current_row()
        if not row:
            Toast.show(self, "请先选择一条计划", "error")
            return
        if confirm(self, "删除教学计划",
                   f"确定删除「{row['class_name']} · {row['course_name']}」的教学计划吗？",
                   danger=True):
            self.ctx.db.x("DELETE FROM plan_teacher WHERE plan_id=?", (row["id"],))
            self.ctx.db.delete("teaching_plan", row["id"])
            self.refresh()
            self.ctx.notify_data()
            Toast.show(self, "已删除", "success")

    def _copy_plan(self) -> None:
        row = self.crud.table.current_row()
        if not row:
            Toast.show(self, "请先选择一条计划", "error")
            return
        dlg = CopyPlansDialog(self, self.ctx, row)
        if dlg.exec():
            targets = dlg.targets()
            if not targets:
                return
            term_id = self.ctx.term()["id"]
            teachers = [(p["teacher_id"], int(p["hours"] or 0)) for p in row["teachers"]]
            n = 0
            for cid in targets:
                exist = self.ctx.db.q1(
                    "SELECT id FROM teaching_plan WHERE term_id=? AND class_id=? AND course_id=?",
                    (term_id, cid, row["course_id"]))
                if exist:
                    continue
                pid = self.ctx.db.insert("teaching_plan", {
                    "term_id": term_id, "class_id": cid, "course_id": row["course_id"],
                    "weekly_hours": row["weekly_hours"], "note": row.get("note") or ""})
                for tid, hours in teachers:
                    self.ctx.db.insert("plan_teacher",
                                       {"plan_id": pid, "teacher_id": tid, "hours": hours})
                n += 1
            self.refresh()
            self.ctx.notify_data()
            Toast.show(self, f"已复制到 {n} 个班级", "success")

    def _batch_generate(self) -> None:
        """按课程默认周课时，为所有尚无该课程计划的班级批量生成计划。"""
        dlg = FormDialog(self, "按课程批量生成计划", [
            {"key": "course_id", "label": "课程", "type": "combo",
             "options": [(c["name"], c["id"]) for c in
                         self.ctx.db.q("SELECT * FROM course ORDER BY id")]},
            {"key": "weekly", "label": "周课时", "type": "int", "min": 1, "max": 20, "default": 2},
            {"key": "teacher_id", "label": "默认任课教师", "type": "combo",
             "options": [(t["name"], t["id"]) for t in
                         self.ctx.db.q("SELECT * FROM teacher ORDER BY id")]},
        ])
        if not (dlg.exec() and dlg.result_values):
            return
        v = dlg.result_values
        term_id = self.ctx.term()["id"]
        n = 0
        for c in self.ctx.db.q("SELECT * FROM klass ORDER BY id"):
            exist = self.ctx.db.q1(
                "SELECT id FROM teaching_plan WHERE term_id=? AND class_id=? AND course_id=?",
                (term_id, c["id"], v["course_id"]))
            if exist:
                continue
            pid = self.ctx.db.insert("teaching_plan", {
                "term_id": term_id, "class_id": c["id"], "course_id": v["course_id"],
                "weekly_hours": v["weekly"], "note": "批量生成"})
            self.ctx.db.insert("plan_teacher", {"plan_id": pid, "teacher_id": v["teacher_id"],
                                                "hours": v["weekly"]})
            n += 1
        self.refresh()
        self.ctx.notify_data()
        Toast.show(self, f"已为 {n} 个班级生成计划", "success")
