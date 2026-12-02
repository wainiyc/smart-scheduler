"""组织与人员管理：年级/专业、班级、教师、学生、走班教学班。"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QSplitter, QTabWidget, QVBoxLayout, QWidget

from ui.pages.base import Page
from ui.widgets.common import Card, Toast, muted
from ui.widgets.crud import CrudTab


class OrgPage(Page):
    title = "组织与人员"
    subtitle = "年级专业、班级、教师、学生与走班教学班，全部支持 Excel 批量导入导出"

    def build(self) -> None:
        self.tabs = QTabWidget()
        self.root.addWidget(self.tabs, 1)

        # ---------------- 年级 / 专业 ----------------
        grade_tab = QWidget()
        gl = QHBoxLayout(grade_tab)
        gl.setContentsMargins(12, 12, 12, 12)
        gl.setSpacing(12)
        self.grade_crud = CrudTab(
            self.ctx, "grade",
            [("name", "年级名称", 160), ("major_count", "专业数", 80), ("class_count", "班级数", 80),
             ("note", "备注", 200)],
            self._load_grades,
            lambda row: [{"key": "name", "label": "年级名称", "required": True},
                         {"key": "note", "label": "备注"}],
            title="年级", import_kind="grade", search_keys=("name",), compact=True,
        )
        self.major_crud = CrudTab(
            self.ctx, "major",
            [("name", "专业名称", 180), ("grade_name", "所属年级", 120), ("note", "备注", 200)],
            self._load_majors,
            lambda row: [{"key": "name", "label": "专业名称", "required": True},
                         {"key": "grade_id", "label": "所属年级", "type": "combo",
                          "options": self._grade_opts()},
                         {"key": "note", "label": "备注"}],
            title="专业", compact=True,
        )
        grade_card = Card("年级", "按入学年级划分")
        grade_card.add(self.grade_crud)
        major_card = Card("专业", "职高/中专可按专业细分")
        major_card.add(self.major_crud)
        gl.addWidget(grade_card, 1)
        gl.addWidget(major_card, 1)
        self.tabs.addTab(grade_tab, "年级 / 专业")

        # ---------------- 班级 ----------------
        self.class_crud = CrudTab(
            self.ctx, "klass",
            [("name", "班级名称", 150), ("grade_name", "年级", 90), ("major_name", "专业", 110),
             ("student_count", "人数", 60), ("head_teacher_name", "班主任", 90),
             ("room_name", "固定教室", 130)],
            self._load_classes,
            lambda row: [
                {"key": "name", "label": "班级名称", "required": True},
                {"key": "grade_id", "label": "所属年级", "type": "combo",
                 "options": self._grade_opts()},
                {"key": "major_id", "label": "所属专业", "type": "combo",
                 "options": [("（无）", None)] + self._major_opts()},
                {"key": "student_count", "label": "学生人数", "type": "int", "min": 0, "max": 300,
                 "default": 45},
                {"key": "head_teacher_id", "label": "班主任", "type": "combo",
                 "options": [("（未指定）", None)] + self._teacher_opts()},
                {"key": "room_id", "label": "固定教室", "type": "combo",
                 "options": [("（未指定）", None)] + self._room_opts()},
                {"key": "note", "label": "备注"},
            ],
            import_kind="klass", search_keys=("name", "grade_name"),
            delete_check=self._class_delete_check,
        )
        c_card = Card("班级", "人数用于教室容量校验，班主任可作为班会课教师")
        c_card.add(self.class_crud)
        self.tabs.addTab(c_card, "班级")

        # ---------------- 教师 ----------------
        self.teacher_crud = CrudTab(
            self.ctx, "teacher",
            [("code", "工号", 90), ("name", "姓名", 100), ("subject", "学科", 100),
             ("dept", "部门", 110), ("max_per_day", "日课时上限", 100),
             ("plan_hours", "计划课时", 90), ("note", "备注", 160)],
            self._load_teachers,
            lambda row: [
                {"key": "code", "label": "工号"},
                {"key": "name", "label": "姓名", "required": True},
                {"key": "subject", "label": "学科"},
                {"key": "dept", "label": "部门"},
                {"key": "max_per_day", "label": "日课时上限", "type": "int", "min": 1, "max": 12,
                 "default": 6},
                {"key": "note", "label": "备注"},
            ],
            import_kind="teacher", search_keys=("code", "name", "subject", "dept"),
            delete_check=self._teacher_delete_check,
        )
        t_card = Card("教师", "工号唯一，日课时上限用于软约束优化")
        t_card.add(self.teacher_crud)
        self.tabs.addTab(t_card, "教师")

        # ---------------- 学生 ----------------
        self.student_crud = CrudTab(
            self.ctx, "student",
            [("sno", "学号", 120), ("name", "姓名", 110), ("gender", "性别", 60),
             ("class_name", "班级", 140), ("tc_name", "走班教学班", 150), ("note", "备注", 140)],
            self._load_students,
            lambda row: [
                {"key": "sno", "label": "学号"},
                {"key": "name", "label": "姓名", "required": True},
                {"key": "gender", "label": "性别", "type": "combo",
                 "options": [("男", "男"), ("女", "女")]},
                {"key": "class_id", "label": "所属班级", "type": "combo",
                 "options": self._class_opts()},
                {"key": "teaching_class_id", "label": "走班教学班", "type": "combo",
                 "options": [("（无）", None)] + self._tc_opts()},
                {"key": "note", "label": "备注"},
            ],
            import_kind="student", search_keys=("sno", "name", "class_name"),
        )
        s_card = Card("学生", "支持走班教学班归属，可按班级筛选")
        s_card.add(self.student_crud)
        self.tabs.addTab(s_card, "学生")

        # ---------------- 走班教学班 ----------------
        self.tc_crud = CrudTab(
            self.ctx, "teaching_class",
            [("name", "教学班名称", 170), ("course_name", "课程", 110),
             ("teacher_name", "任课教师", 110), ("room_name", "固定教室", 140),
             ("member_count", "成员数", 80)],
            self._load_tcs,
            lambda row: [
                {"key": "name", "label": "教学班名称", "required": True},
                {"key": "course_id", "label": "课程", "type": "combo",
                 "options": self._course_opts()},
                {"key": "teacher_id", "label": "任课教师", "type": "combo",
                 "options": [("（未指定）", None)] + self._teacher_opts()},
                {"key": "room_id", "label": "固定教室", "type": "combo",
                 "options": [("（未指定）", None)] + self._room_opts()},
                {"key": "note", "label": "备注"},
            ],
            search_keys=("name",),
        )
        tc_card = Card("走班教学班", "跨班学生组成教学班，学生页可指定归属")
        tc_card.add(self.tc_crud)
        self.tabs.addTab(tc_card, "走班教学班")

        self.grade_crud.changed.connect(self.major_crud.refresh)
        self.grade_crud.changed.connect(self.class_crud.refresh)
        self.major_crud.changed.connect(self.class_crud.refresh)

    # ------------------------------------------------------------------
    # 选项
    # ------------------------------------------------------------------
    def _grade_opts(self):
        return [(g["name"], g["id"]) for g in self.ctx.db.q("SELECT * FROM grade ORDER BY id")]

    def _major_opts(self):
        return [(m["name"], m["id"]) for m in self.ctx.db.q("SELECT * FROM major ORDER BY id")]

    def _teacher_opts(self):
        return [(f'{t["name"]}（{t["subject"] or "—"}）', t["id"])
                for t in self.ctx.db.q("SELECT * FROM teacher ORDER BY id")]

    def _room_opts(self):
        return [(r["name"], r["id"]) for r in self.ctx.db.q("SELECT * FROM room ORDER BY id")]

    def _class_opts(self):
        return [(c["name"], c["id"]) for c in self.ctx.db.q("SELECT * FROM klass ORDER BY id")]

    def _course_opts(self):
        return [(c["name"], c["id"]) for c in self.ctx.db.q("SELECT * FROM course ORDER BY id")]

    def _tc_opts(self):
        return [(t["name"], t["id"]) for t in self.ctx.db.q("SELECT * FROM teaching_class ORDER BY id")]

    # ------------------------------------------------------------------
    # 加载
    # ------------------------------------------------------------------
    def _load_grades(self):
        rows = self.ctx.db.q("SELECT * FROM grade ORDER BY id")
        for r in rows:
            r["major_count"] = self.ctx.db.scalar(
                "SELECT COUNT(*) FROM major WHERE grade_id=?", (r["id"],))
            r["class_count"] = self.ctx.db.scalar(
                "SELECT COUNT(*) FROM klass WHERE grade_id=?", (r["id"],))
        return rows

    def _load_majors(self):
        rows = self.ctx.db.q("SELECT * FROM major ORDER BY id")
        gmap = {g["id"]: g["name"] for g in self.ctx.db.q("SELECT id,name FROM grade")}
        for r in rows:
            r["grade_name"] = gmap.get(r["grade_id"], "")
        return rows

    def _load_classes(self):
        rows = self.ctx.db.q("SELECT * FROM klass ORDER BY id")
        gmap = {g["id"]: g["name"] for g in self.ctx.db.q("SELECT id,name FROM grade")}
        mmap = {m["id"]: m["name"] for m in self.ctx.db.q("SELECT id,name FROM major")}
        tmap = {t["id"]: t["name"] for t in self.ctx.db.q("SELECT id,name FROM teacher")}
        rmap = {r["id"]: r["name"] for r in self.ctx.db.q("SELECT id,name FROM room")}
        for r in rows:
            r["grade_name"] = gmap.get(r["grade_id"], "")
            r["major_name"] = mmap.get(r["major_id"], "")
            r["head_teacher_name"] = tmap.get(r["head_teacher_id"], "")
            r["room_name"] = rmap.get(r["room_id"], "")
        return rows

    def _load_teachers(self):
        rows = self.ctx.db.q("SELECT * FROM teacher ORDER BY id")
        for r in rows:
            r["plan_hours"] = self.ctx.db.scalar(
                "SELECT COALESCE(SUM(hours),0) FROM plan_teacher WHERE teacher_id=?", (r["id"],))
        return rows

    def _load_students(self):
        rows = self.ctx.db.q("SELECT * FROM student ORDER BY class_id, id")
        cmap = {c["id"]: c["name"] for c in self.ctx.db.q("SELECT id,name FROM klass")}
        tmap = {t["id"]: t["name"] for t in self.ctx.db.q("SELECT id,name FROM teaching_class")}
        for r in rows:
            r["class_name"] = cmap.get(r["class_id"], "")
            r["tc_name"] = tmap.get(r["teaching_class_id"], "")
        return rows

    def _load_tcs(self):
        rows = self.ctx.db.q("SELECT * FROM teaching_class ORDER BY id")
        cmap = {c["id"]: c["name"] for c in self.ctx.db.q("SELECT id,name FROM course")}
        tmap = {t["id"]: t["name"] for t in self.ctx.db.q("SELECT id,name FROM teacher")}
        rmap = {r["id"]: r["name"] for r in self.ctx.db.q("SELECT id,name FROM room")}
        for r in rows:
            r["course_name"] = cmap.get(r["course_id"], "")
            r["teacher_name"] = tmap.get(r["teacher_id"], "")
            r["room_name"] = rmap.get(r["room_id"], "")
            r["member_count"] = self.ctx.db.scalar(
                "SELECT COUNT(*) FROM student WHERE teaching_class_id=?", (r["id"],))
        return rows

    # ------------------------------------------------------------------
    # 删除校验
    # ------------------------------------------------------------------
    def _class_delete_check(self, row) -> str | None:
        n = self.ctx.db.scalar("SELECT COUNT(*) FROM student WHERE class_id=?", (row["id"],))
        p = self.ctx.db.scalar("SELECT COUNT(*) FROM teaching_plan WHERE class_id=?", (row["id"],))
        if n or p:
            return f"该班级下还有 {n} 名学生、{p} 条教学计划，请先清理后再删除"
        return None

    def _teacher_delete_check(self, row) -> str | None:
        p = self.ctx.db.scalar("SELECT COUNT(*) FROM plan_teacher WHERE teacher_id=?", (row["id"],))
        if p:
            return f"该教师仍承担 {p} 条教学计划，请先解除任课关系"
        return None

    def refresh(self) -> None:
        for tab in (self.grade_crud, self.major_crud, self.class_crud, self.teacher_crud,
                    self.student_crud, self.tc_crud):
            tab.refresh()
