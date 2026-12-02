"""
领域数据快照（DataSnapshot）。

把一次排课所需的全部数据从 SQLite 一次性读入内存，构建查询索引与约束缓存，
供排课引擎（engine）、规则校验器（validator）与统计模块共享。
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any

DAY_NAMES = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
COURSE_TYPES = ["必修", "选修", "活动"]
ROOM_TYPES = ["普通", "多媒体", "实验室", "操场"]
DAYS = 5  # 默认排课 5 天（周一~周五），可在设置中扩展


class DataSnapshot:
    """学期维度的只读数据快照。"""

    def __init__(self, db, term_id: int | None = None):
        self.db = db
        term = db.q1("SELECT * FROM term WHERE id=?", (term_id,)) if term_id else db.current_term()
        if term is None:
            raise RuntimeError("尚未创建学期，无法排课")
        self.term: dict = term
        self.term_id: int = term["id"]

        # ---- 节次 ----
        self.periods: list[dict] = db.teach_periods(self.term_id)
        self.period_count: int = max([p["teach_index"] for p in self.periods], default=8)
        self.period_names: dict[int, str] = {p["teach_index"]: p["name"] for p in self.periods}
        self.period_times: dict[int, tuple[str, str]] = {
            p["teach_index"]: (p["start_time"], p["end_time"]) for p in self.periods
        }
        self.days: list[int] = list(range(1, DAYS + 1))

        # ---- 基础实体 ----
        self.classes: dict[int, dict] = {r["id"]: r for r in db.q("SELECT * FROM klass ORDER BY id")}
        self.teachers: dict[int, dict] = {r["id"]: r for r in db.q("SELECT * FROM teacher ORDER BY id")}
        self.courses: dict[int, dict] = {r["id"]: r for r in db.q("SELECT * FROM course ORDER BY id")}
        self.rooms: dict[int, dict] = {r["id"]: r for r in db.q("SELECT * FROM room ORDER BY id")}
        self.grades: dict[int, dict] = {r["id"]: r for r in db.q("SELECT * FROM grade ORDER BY id")}
        self.majors: dict[int, dict] = {r["id"]: r for r in db.q("SELECT * FROM major ORDER BY id")}

        # ---- 教学计划 ----
        self.plans: list[dict] = db.q(
            "SELECT * FROM teaching_plan WHERE term_id=? ORDER BY class_id, id", (self.term_id,)
        )
        self.plan_teachers: dict[int, list[dict]] = defaultdict(list)
        for r in db.q("SELECT * FROM plan_teacher ORDER BY id"):
            self.plan_teachers[r["plan_id"]].append(r)

        # ---- 教室兼容关系 ----
        self.compat: dict[str, set[str]] = defaultdict(set)
        for r in db.q("SELECT * FROM room_course_compat WHERE allow=1"):
            self.compat[r["course_type"]].add(r["room_type"])

        # ---- 禁排规则（展开为 (day, period) 集合） ----
        self.unavail_raw: list[dict] = db.q("SELECT * FROM rule_unavail")
        self.blocked: dict[tuple[str, int], set[tuple[int, int]]] = defaultdict(set)
        all_slots = [(d, p) for d in self.days for p in range(1, self.period_count + 1)]
        for r in self.unavail_raw:
            scope = r["scope"]
            days = [r["day"]] if r["day"] else self.days
            pers = [r["period"]] if r["period"] else range(1, self.period_count + 1)
            key = (scope, r["ref_id"])
            for d in days:
                for p in pers:
                    self.blocked[key].add((d, p))
        self._all_slots = set(all_slots)

        # ---- 预排 ----
        self.preassigns: list[dict] = db.q(
            "SELECT * FROM preassign WHERE term_id=? ORDER BY day, period", (self.term_id,)
        )
        self.preassign_map: dict[tuple[int, int], dict] = {}
        for r in self.preassigns:
            self.preassign_map[(r["class_id"], r["course_id"])] = r

        # ---- 连堂 ----
        self.double_rules: dict[int, int] = {
            r["plan_id"]: int(r["length"]) for r in db.q("SELECT * FROM rule_double")
        }

        # ---- 教师互斥 ----
        self.mutex_teacher: list[dict] = db.q("SELECT * FROM rule_mutex_teacher")
        self.mutex_partners: dict[int, set[int]] = defaultdict(set)
        for r in self.mutex_teacher:
            self.mutex_partners[r["teacher_a"]].add(r["teacher_b"])
            self.mutex_partners[r["teacher_b"]].add(r["teacher_a"])

        # ---- 课程互斥 ----
        self.mutex_course: list[dict] = db.q("SELECT * FROM rule_mutex_course")
        self.mutex_course_global: dict[int, set[int]] = defaultdict(set)
        self.mutex_course_by_class: dict[int, dict[int, set[int]]] = defaultdict(
            lambda: defaultdict(set)
        )
        for r in self.mutex_course:
            a, b = r["course_a"], r["course_b"]
            if r["class_id"]:
                self.mutex_course_by_class[r["class_id"]][a].add(b)
                self.mutex_course_by_class[r["class_id"]][b].add(a)
            else:
                self.mutex_course_global[a].add(b)
                self.mutex_course_global[b].add(a)

        # ---- 分布偏好 ----
        self.prefs: dict[int, dict] = {r["class_id"]: r for r in db.q("SELECT * FROM rule_pref")}

        # ---- 派生索引 ----
        self.class_plans: dict[int, list[dict]] = defaultdict(list)
        for p in self.plans:
            self.class_plans[p["class_id"]].append(p)
        self._room_cache: dict[int, list[dict]] = {}

    # ------------------------------------------------------------------
    # 查询辅助
    # ------------------------------------------------------------------
    def class_name(self, cid: int) -> str:
        return self.classes.get(cid, {}).get("name", f"班级{cid}")

    def teacher_name(self, tid: int | None) -> str:
        if not tid:
            return ""
        return self.teachers.get(tid, {}).get("name", f"教师{tid}")

    def course_name(self, cid: int) -> str:
        return self.courses.get(cid, {}).get("name", f"课程{cid}")

    def room_name(self, rid: int | None) -> str:
        if not rid:
            return ""
        return self.rooms.get(rid, {}).get("name", f"教室{rid}")

    def course_color(self, cid: int) -> str:
        return self.courses.get(cid, {}).get("color") or "#5B8FF9"

    def allowed_room_types(self, course_id: int) -> set[str]:
        """某课程允许的教室类型集合（显式指定 > 兼容关系表）。"""
        course = self.courses.get(course_id)
        if not course:
            return set(ROOM_TYPES)
        if course.get("room_type"):
            return {course["room_type"]}
        allowed = self.compat.get(course.get("type", "必修"), set())
        return set(allowed) if allowed else set(ROOM_TYPES)

    def room_candidates(self, course_id: int, class_id: int | None = None) -> list[dict]:
        """可用教室列表（容量足够 + 类型匹配），按容量升序（优先小教室）。"""
        types = self.allowed_room_types(course_id)
        need = self.classes.get(class_id, {}).get("student_count", 0) if class_id else 0
        out = [
            r for r in self.rooms.values()
            if r["type"] in types and (r["capacity"] or 0) >= need
        ]
        out.sort(key=lambda r: (r["capacity"] or 0, r["id"]))
        return out

    def home_room(self, class_id: int) -> int | None:
        return self.classes.get(class_id, {}).get("room_id")

    def is_blocked(self, scope: str, ref_id: int | None, day: int, period: int) -> bool:
        if not ref_id:
            return False
        return (day, period) in self.blocked.get((scope, ref_id), ())

    def class_max_per_day(self, class_id: int) -> int:
        return int(self.prefs.get(class_id, {}).get("max_per_day") or self.period_count)

    def class_even_spread(self, class_id: int) -> bool:
        return bool(self.prefs.get(class_id, {}).get("even_spread", 1))

    def teacher_max_per_day(self, teacher_id: int | None) -> int:
        if not teacher_id:
            return self.period_count
        return int(self.teachers.get(teacher_id, {}).get("max_per_day") or self.period_count)

    def has_mutex_course(self, class_id: int, course_a: int, course_b: int) -> bool:
        if not course_a or not course_b:
            return False
        if course_b in self.mutex_course_global.get(course_a, ()):
            return True
        per_class: dict[int, set[int]] = self.mutex_course_by_class.get(class_id, {})
        return course_b in per_class.get(course_a, ())

    # ------------------------------------------------------------------
    def label(self, kind: str, row_id: Any) -> str:
        """通用 + 友好名称。"""
        if kind == "class":
            return self.class_name(row_id)
        if kind == "teacher":
            return self.teacher_name(row_id)
        if kind == "room":
            return self.room_name(row_id)
        if kind == "course":
            return self.course_name(row_id)
        return str(row_id).replace(",", " / ")
