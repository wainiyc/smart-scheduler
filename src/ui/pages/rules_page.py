"""排课规则配置：禁排、预排、连堂、互斥、课时分布偏好。"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QTabWidget, QVBoxLayout, QWidget)

from core.domain import DAY_NAMES
from core.validator import HARD, Validator
from ui import theme
from ui.pages.base import Page
from ui.widgets.common import Card, Table, Toast, button, divider, muted
from ui.widgets.crud import CrudTab

DAY_OPTS = [("每天", 0)] + [(DAY_NAMES[i], i + 1) for i in range(5)]


class RulesPage(Page):
    title = "排课规则"
    subtitle = "硬约束自动校验，软约束、禁排与预排灵活配置"

    def build(self) -> None:
        snap_periods = self.ctx.snapshot().period_names
        self.period_opts = [("全天", 0)] + [(snap_periods[i], i) for i in sorted(snap_periods)]

        info = Card()
        row = QHBoxLayout()
        row.setSpacing(10)
        for text, color in (("硬约束：教师/班级/教室冲突 · 课时守恒 · 容量 · 类型匹配", "#E5484D"),
                            ("软约束：禁排 · 预排 · 连堂 · 互斥 · 日上限 · 分布均匀", "#E8A33D")):
            lb = QLabel(text)
            lb.setWordWrap(True)
            lb.setStyleSheet(f"color: {color}; font-size: 12px;")
            row.addWidget(lb, 1)
        row.addWidget(button("校验当前课表", "secondary", "check", self._validate_now))
        info.add_layout(row)
        self.root.addWidget(info)

        self.tabs = QTabWidget()
        self.root.addWidget(self.tabs, 1)

        # ---------------- 禁排 ----------------
        self.unavail = CrudTab(
            self.ctx, "rule_unavail",
            [("scope_text", "对象类型", 90), ("target_text", "对象", 180),
             ("day_text", "星期", 80), ("period_text", "节次", 90), ("reason", "原因", 260)],
            self._load_unavail,
            lambda row: [
                {"key": "target", "label": "规则对象", "type": "combo",
                 "options": self._target_options()},
                {"key": "day", "label": "星期", "type": "combo", "options": DAY_OPTS},
                {"key": "period", "label": "节次", "type": "combo", "options": self.period_opts},
                {"key": "reason", "label": "原因"},
            ],
            transform=self._unavail_transform,
            search_keys=("target_text", "reason"),
        )
        c1 = Card("禁排规则", "可对教师 / 班级 / 教室 / 课程设置禁排时段")
        c1.add(self.unavail)
        self.tabs.addTab(c1, "禁排规则")

        # ---------------- 预排 ----------------
        self.preassign = CrudTab(
            self.ctx, "preassign",
            [("class_name", "班级", 130), ("course_name", "课程", 110),
             ("teacher_name", "教师", 100), ("room_name", "教室", 130),
             ("day_text", "星期", 80), ("period_text", "节次", 90), ("note", "说明", 200)],
            self._load_preassign,
            lambda row: [
                {"key": "class_id", "label": "班级", "type": "combo", "options": self._class_opts()},
                {"key": "course_id", "label": "课程", "type": "combo",
                 "options": self._course_opts()},
                {"key": "teacher_id", "label": "教师", "type": "combo",
                 "options": [("（跟随教学计划）", None)] + self._teacher_opts()},
                {"key": "room_id", "label": "教室", "type": "combo",
                 "options": [("（自动匹配）", None)] + self._room_opts()},
                {"key": "day", "label": "星期", "type": "combo", "options": DAY_OPTS[1:]},
                {"key": "period", "label": "节次", "type": "combo", "options": self.period_opts[1:]},
                {"key": "note", "label": "说明"},
            ],
            transform=lambda v, row: {**v, "term_id": self.ctx.term()["id"],
                                       "day": v["day"] or 1, "period": v["period"] or 1},
            search_keys=("class_name", "course_name"),
        )
        c2 = Card("预排 / 固定课", "如班会固定周一第 1 节；排课时优先占位，不被覆盖")
        c2.add(self.preassign)
        self.tabs.addTab(c2, "预排固定课")

        # ---------------- 连堂 ----------------
        self.double = CrudTab(
            self.ctx, "rule_double",
            [("plan_text", "教学计划", 260), ("length_text", "连排节数", 100)],
            self._load_double,
            lambda row: [
                {"key": "plan_id", "label": "教学计划", "type": "combo",
                 "options": self._plan_options()},
                {"key": "length", "label": "连排节数", "type": "combo",
                 "options": [("2 节连排", 2), ("3 节连排", 3), ("4 节连排", 4)]},
            ],
            search_keys=("plan_text",),
        )
        c3 = Card("连堂规则", "指定教学计划按连排课块排课（如两节连上的实验课）")
        c3.add(self.double)
        self.tabs.addTab(c3, "连堂规则")

        # ---------------- 互斥 ----------------
        mutex = QWidget()
        ml = QHBoxLayout(mutex)
        ml.setContentsMargins(12, 12, 12, 12)
        ml.setSpacing(12)
        self.mutex_teacher = CrudTab(
            self.ctx, "rule_mutex_teacher",
            [("a_name", "教师 A", 130), ("b_name", "教师 B", 130), ("note", "说明", 160)],
            self._load_mutex_teacher,
            lambda row: [
                {"key": "teacher_a", "label": "教师 A", "type": "combo",
                 "options": self._teacher_opts()},
                {"key": "teacher_b", "label": "教师 B", "type": "combo",
                 "options": self._teacher_opts()},
                {"key": "note", "label": "说明"},
            ],
            search_keys=("a_name", "b_name"), compact=True,
        )
        self.mutex_course = CrudTab(
            self.ctx, "rule_mutex_course",
            [("a_name", "课程 A", 120), ("b_name", "课程 B", 120), ("class_name", "范围", 140),
             ("note", "说明", 150)],
            self._load_mutex_course,
            lambda row: [
                {"key": "course_a", "label": "课程 A", "type": "combo",
                 "options": self._course_opts()},
                {"key": "course_b", "label": "课程 B", "type": "combo",
                 "options": self._course_opts()},
                {"key": "class_id", "label": "生效范围", "type": "combo",
                 "options": [("全部班级", 0)] + self._class_opts()},
                {"key": "note", "label": "说明"},
            ],
            transform=lambda v, row: {**v, "class_id": v["class_id"] or None},
            search_keys=("a_name", "b_name"), compact=True,
        )
        cm1 = Card("教师互斥", "两位教师不能排在同一节（如集体备课）")
        cm1.add(self.mutex_teacher)
        cm2 = Card("课程互斥", "同一班级两门课不能排在同一天")
        cm2.add(self.mutex_course)
        ml.addWidget(cm1, 1)
        ml.addWidget(cm2, 1)
        self.tabs.addTab(mutex, "互斥规则")

        # ---------------- 分布偏好 ----------------
        self.pref = CrudTab(
            self.ctx, "rule_pref",
            [("class_name", "班级", 160), ("max_per_day", "日课时上限", 120),
             ("even_text", "周分布均匀", 120)],
            self._load_pref,
            lambda row: [
                {"key": "class_id", "label": "班级", "type": "combo", "options": self._class_opts()},
                {"key": "max_per_day", "label": "日课时上限", "type": "int", "min": 1, "max": 12,
                 "default": 7, "suffix": " 节"},
                {"key": "even_spread", "label": "周分布均匀", "type": "combo",
                 "options": [("开启（推荐）", 1), ("关闭", 0)]},
            ],
            search_keys=("class_name",),
        )
        self.pref._save = self._save_pref   # 按班级 upsert
        c5 = Card("课时分布偏好", "软约束：排课引擎会主动优化这些偏好，不影响可行性")
        c5.add(self.pref)
        self.tabs.addTab(c5, "分布偏好")

    # ------------------------------------------------------------------
    # 选项
    # ------------------------------------------------------------------
    def _target_options(self):
        opts = []
        for t in self.ctx.db.q("SELECT * FROM teacher ORDER BY id"):
            opts.append((f'教师 · {t["name"]}', f"teacher:{t['id']}"))
        for c in self.ctx.db.q("SELECT * FROM klass ORDER BY id"):
            opts.append((f'班级 · {c["name"]}', f"class:{c['id']}"))
        for r in self.ctx.db.q("SELECT * FROM room ORDER BY id"):
            opts.append((f'教室 · {r["name"]}', f"room:{r['id']}"))
        for c in self.ctx.db.q("SELECT * FROM course ORDER BY id"):
            opts.append((f'课程 · {c["name"]}', f"course:{c['id']}"))
        return opts

    def _class_opts(self):
        return [(c["name"], c["id"]) for c in self.ctx.db.q("SELECT * FROM klass ORDER BY id")]

    def _course_opts(self):
        return [(c["name"], c["id"]) for c in self.ctx.db.q("SELECT * FROM course ORDER BY id")]

    def _teacher_opts(self):
        return [(f'{t["name"]}（{t["subject"] or "—"}）', t["id"])
                for t in self.ctx.db.q("SELECT * FROM teacher ORDER BY id")]

    def _room_opts(self):
        return [(r["name"], r["id"]) for r in self.ctx.db.q("SELECT * FROM room ORDER BY id")]

    def _plan_options(self):
        rows = self.ctx.db.q(
            "SELECT tp.id, k.name AS cn, c.name AS con FROM teaching_plan tp "
            "LEFT JOIN klass k ON k.id=tp.class_id LEFT JOIN course c ON c.id=tp.course_id "
            "ORDER BY tp.class_id, tp.id")
        return [(f'{r["cn"]} · {r["con"]}', r["id"]) for r in rows]

    # ------------------------------------------------------------------
    # 加载
    # ------------------------------------------------------------------
    def _load_unavail(self):
        rows = self.ctx.db.q("SELECT * FROM rule_unavail ORDER BY scope, ref_id")
        type_map = {"teacher": "教师", "class": "班级", "room": "教室", "course": "课程"}
        for r in rows:
            r["scope_text"] = type_map.get(r["scope"], r["scope"])
            r["target_text"] = self.ctx.db.q1(
                f"SELECT name FROM {r['scope'] if r['scope'] != 'class' else 'klass'} WHERE id=?",
                (r["ref_id"],))
            r["target_text"] = (r["target_text"] or {}).get("name", "—")
            r["day_text"] = "每天" if not r["day"] else DAY_NAMES[r["day"] - 1]
            r["period_text"] = "全天" if not r["period"] else f"第{r['period']}节"
        return rows

    def _unavail_transform(self, v: dict, row) -> dict:
        target = str(v.get("target") or "")
        scope, _, ref = target.partition(":")
        if not scope or not ref:
            raise ValueError("请选择规则对象")
        return {"scope": scope, "ref_id": int(ref), "day": v.get("day") or None,
                "period": v.get("period") or None, "reason": v.get("reason", "")}

    def _load_preassign(self):
        rows = self.ctx.db.q(
            "SELECT p.*, k.name AS class_name, c.name AS course_name, t.name AS teacher_name, "
            "r.name AS room_name FROM preassign p LEFT JOIN klass k ON k.id=p.class_id "
            "LEFT JOIN course c ON c.id=p.course_id LEFT JOIN teacher t ON t.id=p.teacher_id "
            "LEFT JOIN room r ON r.id=p.room_id ORDER BY p.day, p.period")
        for r in rows:
            r["day_text"] = DAY_NAMES[r["day"] - 1] if r["day"] else ""
            r["period_text"] = f"第{r['period']}节" if r["period"] else ""
        return rows

    def _load_double(self):
        rows = self.ctx.db.q("SELECT * FROM rule_double ORDER BY id")
        for r in rows:
            plan = self.ctx.db.q1(
                "SELECT k.name AS cn, c.name AS con FROM teaching_plan tp "
                "LEFT JOIN klass k ON k.id=tp.class_id LEFT JOIN course c ON c.id=tp.course_id "
                "WHERE tp.id=?", (r["plan_id"],))
            r["plan_text"] = f'{plan["cn"]} · {plan["con"]}' if plan else "—"
            r["length_text"] = f'{r["length"]} 节连排'
        return rows

    def _load_mutex_teacher(self):
        rows = self.ctx.db.q("SELECT * FROM rule_mutex_teacher ORDER BY id")
        tmap = {t["id"]: t["name"] for t in self.ctx.db.q("SELECT id,name FROM teacher")}
        for r in rows:
            r["a_name"] = tmap.get(r["teacher_a"], "—")
            r["b_name"] = tmap.get(r["teacher_b"], "—")
        return rows

    def _load_mutex_course(self):
        rows = self.ctx.db.q("SELECT * FROM rule_mutex_course ORDER BY id")
        cmap = {c["id"]: c["name"] for c in self.ctx.db.q("SELECT id,name FROM course")}
        kmap = {k["id"]: k["name"] for k in self.ctx.db.q("SELECT id,name FROM klass")}
        for r in rows:
            r["a_name"] = cmap.get(r["course_a"], "—")
            r["b_name"] = cmap.get(r["course_b"], "—")
            r["class_name"] = kmap.get(r["class_id"], "全部班级")
        return rows

    def _load_pref(self):
        rows = self.ctx.db.q(
            "SELECT p.*, k.name AS class_name FROM rule_pref p "
            "LEFT JOIN klass k ON k.id=p.class_id ORDER BY p.class_id")
        for r in rows:
            r["even_text"] = "开启" if r["even_spread"] else "关闭"
        return rows

    def _save_pref(self, values: dict, row) -> bool:
        try:
            exist = self.ctx.db.q1("SELECT id FROM rule_pref WHERE class_id=?",
                                   (values["class_id"],))
            data = {"class_id": values["class_id"], "max_per_day": values["max_per_day"],
                    "even_spread": values["even_spread"]}
            if exist:
                self.ctx.db.update("rule_pref", exist["id"], data)
            else:
                self.ctx.db.insert("rule_pref", data)
            return True
        except Exception as exc:
            Toast.show(self, f"保存失败：{exc}", "error")
            return False

    # ------------------------------------------------------------------
    def refresh(self) -> None:
        for tab in (self.unavail, self.preassign, self.double, self.mutex_teacher,
                    self.mutex_course, self.pref):
            tab.refresh()

    def _validate_now(self) -> None:
        vid = self.ctx.current_version_id
        if not vid:
            Toast.show(self, "当前没有课表版本", "error")
            return
        snap = self.ctx.snapshot()
        entries = self.ctx.service.entries(vid, refresh=True)
        conflicts = Validator(snap).validate(entries)
        summary = Validator(snap).summary(conflicts)
        dlg = _ConflictDialog(self, conflicts, summary)
        dlg.exec()


class _ConflictDialog(QDialog):
    def __init__(self, parent, conflicts, summary):
        super().__init__(parent)
        self.setWindowTitle("课表校验结果")
        self.resize(980, 600)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 14)
        lay.setSpacing(12)
        head = QLabel(
            f"硬冲突 {summary['hard']} 项　软约束提醒 {summary['soft']} 项　合计 {summary['total']} 项")
        head.setObjectName("H1")
        head.setStyleSheet(f"color: {theme.c('danger') if summary['hard'] else theme.c('success')};")
        lay.addWidget(head)
        table = Table([("level_text", "级别", 70), ("type", "类型", 150),
                       ("message", "说明", 640)])
        rows = []
        for c in conflicts:
            rows.append({**c, "level_text": "硬冲突" if c["level"] == HARD else "软约束"})
        table.load(rows)
        lay.addWidget(table, 1)
        bar = QHBoxLayout()
        bar.addStretch(1)
        bar.addWidget(button("关闭", "primary", None, self.accept))
        lay.addLayout(bar)
