"""
排课规则校验器。

对任意一版课表做**全量硬约束 + 软约束**检查，输出冲突清单（供"冲突统计"、
自动排课结果报告、拖拽调课实时提示共用）。

硬约束：
    1. 教师时间冲突    2. 班级时间冲突    3. 教室时间冲突
    4. 课时数守恒      5. 教室容量满足    6. 教室类型匹配
    7. 禁排规则（教师/班级/教室/课程）    8. 预排固定课
    9. 教师互斥        10. 课程互斥（同天）
软约束：
    11. 连堂规则       12. 班级日课时上限   13. 周课时分布均匀
"""
from __future__ import annotations

from collections import Counter, defaultdict

from .domain import DAY_NAMES, DataSnapshot

HARD = "hard"
SOFT = "soft"


def _overlap(p1: int, p2: int) -> bool:
    """两个周次标记是否在同一周上课（0=每周）。"""
    return p1 == p2 or p1 == 0 or p2 == 0


def _pos(day: int, period: int) -> str:
    day_name = DAY_NAMES[day - 1] if 1 <= day <= 7 else f"第{day}天"
    return f"{day_name}第{period}节"


class Validator:
    def __init__(self, snap: DataSnapshot):
        self.snap = snap

    # ------------------------------------------------------------------
    def validate(self, entries: list[dict]) -> list[dict]:
        out: list[dict] = []
        out.extend(self._teacher_conflict(entries))
        out.extend(self._class_conflict(entries))
        out.extend(self._room_conflict(entries))
        out.extend(self._room_fitness(entries))
        out.extend(self._unavail(entries))
        out.extend(self._preassign(entries))
        out.extend(self._mutex_teacher(entries))
        out.extend(self._mutex_course(entries))
        out.extend(self._hours(entries))
        out.extend(self._double(entries))
        out.extend(self._class_day_load(entries))
        out.sort(key=lambda c: (0 if c["level"] == HARD else 1, c.get("day") or 0,
                                c.get("period") or 0))
        return out

    # ------------------------------------------------------------------
    def _teacher_conflict(self, entries) -> list[dict]:
        groups: dict[tuple, list[dict]] = defaultdict(list)
        for e in entries:
            if e.get("teacher_id"):
                groups[(e["teacher_id"], e["day"], e["period"])].append(e)
        out = []
        for (tid, day, per), lst in groups.items():
            if len(lst) < 2:
                continue
            for i in range(len(lst)):
                for j in range(i + 1, len(lst)):
                    if not _overlap(lst[i].get("week_parity", 0), lst[j].get("week_parity", 0)):
                        continue
                    if lst[i]["class_id"] == lst[j]["class_id"]:
                        continue
                    out.append({
                        "level": HARD, "type": "教师时间冲突",
                        "message": f"教师【{self.snap.teacher_name(tid)}】在 {_pos(day, per)} "
                                   f"同时被 {self.snap.class_name(lst[i]['class_id'])} 与 "
                                   f"{self.snap.class_name(lst[j]['class_id'])} 占用",
                        "day": day, "period": per, "teacher_id": tid,
                        "entry_ids": [lst[i].get("id"), lst[j].get("id")],
                    })
        return out

    def _class_conflict(self, entries) -> list[dict]:
        groups: dict[tuple, list[dict]] = defaultdict(list)
        for e in entries:
            groups[(e["class_id"], e["day"], e["period"])].append(e)
        out = []
        for (cid, day, per), lst in groups.items():
            if len(lst) < 2:
                continue
            for i in range(len(lst)):
                for j in range(i + 1, len(lst)):
                    if not _overlap(lst[i].get("week_parity", 0), lst[j].get("week_parity", 0)):
                        continue
                    out.append({
                        "level": HARD, "type": "班级时间冲突",
                        "message": f"【{self.snap.class_name(cid)}】{_pos(day, per)} 同时排了 "
                                   f"{self.snap.course_name(lst[i]['course_id'])} 与 "
                                   f"{self.snap.course_name(lst[j]['course_id'])}",
                        "day": day, "period": per, "class_id": cid,
                        "entry_ids": [lst[i].get("id"), lst[j].get("id")],
                    })
        return out

    def _room_conflict(self, entries) -> list[dict]:
        groups: dict[tuple, list[dict]] = defaultdict(list)
        for e in entries:
            if e.get("room_id"):
                groups[(e["room_id"], e["day"], e["period"])].append(e)
        out = []
        for (rid, day, per), lst in groups.items():
            if len(lst) < 2:
                continue
            for i in range(len(lst)):
                for j in range(i + 1, len(lst)):
                    if lst[i]["class_id"] == lst[j]["class_id"]:
                        continue
                    if not _overlap(lst[i].get("week_parity", 0), lst[j].get("week_parity", 0)):
                        continue
                    out.append({
                        "level": HARD, "type": "教室时间冲突",
                        "message": f"教室【{self.snap.room_name(rid)}】在 {_pos(day, per)} 同时被 "
                                   f"{self.snap.class_name(lst[i]['class_id'])} 与 "
                                   f"{self.snap.class_name(lst[j]['class_id'])} 占用",
                        "day": day, "period": per, "room_id": rid,
                        "entry_ids": [lst[i].get("id"), lst[j].get("id")],
                    })
        return out

    def _room_fitness(self, entries) -> list[dict]:
        out = []
        for e in entries:
            rid = e.get("room_id")
            if not rid:
                out.append({
                    "level": HARD, "type": "教室未分配",
                    "message": f"【{self.snap.class_name(e['class_id'])}】"
                               f"{self.snap.course_name(e['course_id'])} 在 {_pos(e['day'], e['period'])} 未分配教室",
                    "day": e["day"], "period": e["period"], "entry_ids": [e.get("id")],
                })
                continue
            room = self.snap.rooms.get(rid, {})
            cls = self.snap.classes.get(e["class_id"], {})
            if (room.get("capacity") or 0) < (cls.get("student_count") or 0):
                out.append({
                    "level": HARD, "type": "教室容量不足",
                    "message": f"【{self.snap.class_name(e['class_id'])}】{cls.get('student_count')} 人，"
                               f"教室【{room.get('name')}】容量仅 {room.get('capacity')} 人"
                               f"（{_pos(e['day'], e['period'])}）",
                    "day": e["day"], "period": e["period"], "entry_ids": [e.get("id")],
                })
            allowed = self.snap.allowed_room_types(e["course_id"])
            if room.get("type") not in allowed:
                out.append({
                    "level": HARD, "type": "教室类型不匹配",
                    "message": f"【{self.snap.course_name(e['course_id'])}】需要 "
                               f"{'/'.join(sorted(allowed))} 类教室，实际排入"
                               f"【{room.get('name')}】({room.get('type')})",
                    "day": e["day"], "period": e["period"], "entry_ids": [e.get("id")],
                })
        return out

    def _unavail(self, entries) -> list[dict]:
        out = []
        for e in entries:
            checks = [
                ("teacher", e.get("teacher_id"), f"教师【{self.snap.teacher_name(e.get('teacher_id'))}】"),
                ("class", e["class_id"], f"班级【{self.snap.class_name(e['class_id'])}】"),
                ("room", e.get("room_id"), f"教室【{self.snap.room_name(e.get('room_id'))}】"),
                ("course", e["course_id"], f"课程【{self.snap.course_name(e['course_id'])}】"),
            ]
            for scope, ref, label in checks:
                if self.snap.is_blocked(scope, ref, e["day"], e["period"]):
                    reason = self._unavail_reason(scope, ref, e["day"], e["period"])
                    out.append({
                        "level": HARD, "type": "违反禁排规则",
                        "message": f"{label} 在 {_pos(e['day'], e['period'])} 为禁排时段"
                                   + (f"（{reason}）" if reason else ""),
                        "day": e["day"], "period": e["period"], "entry_ids": [e.get("id")],
                    })
        return out

    def _unavail_reason(self, scope: str, ref: int, day: int, period: int) -> str:
        for r in self.snap.unavail_raw:
            if r["scope"] == scope and r["ref_id"] == ref:
                if (r["day"] in (None, day) and r["period"] in (None, period)):
                    return r.get("reason") or ""
        return ""

    def _preassign(self, entries) -> list[dict]:
        out = []
        for pre in self.snap.preassigns:
            hit = [e for e in entries
                   if e["class_id"] == pre["class_id"] and e["course_id"] == pre["course_id"]]
            at_slot = [e for e in hit if e["day"] == pre["day"] and e["period"] == pre["period"]]
            if not hit:
                out.append({
                    "level": HARD, "type": "预排未落实",
                    "message": f"【{self.snap.class_name(pre['class_id'])}】"
                               f"{self.snap.course_name(pre['course_id'])} 应固定在 "
                               f"{_pos(pre['day'], pre['period'])}，但尚未排课",
                    "day": pre["day"], "period": pre["period"],
                })
            elif not at_slot:
                out.append({
                    "level": HARD, "type": "预排未落实",
                    "message": f"【{self.snap.class_name(pre['class_id'])}】"
                               f"{self.snap.course_name(pre['course_id'])} 未排在预定的 "
                               f"{_pos(pre['day'], pre['period'])}",
                    "day": pre["day"], "period": pre["period"],
                    "entry_ids": [e.get("id") for e in hit],
                })
        return out

    def _mutex_teacher(self, entries) -> list[dict]:
        out = []
        index = {(e.get("teacher_id"), e["day"], e["period"]) for e in entries if e.get("teacher_id")}
        for rule in self.snap.mutex_teacher:
            a, b = rule["teacher_a"], rule["teacher_b"]
            for e in entries:
                if e.get("teacher_id") != a:
                    continue
                if (b, e["day"], e["period"]) in index:
                    out.append({
                        "level": HARD, "type": "教师互斥冲突",
                        "message": f"互斥教师【{self.snap.teacher_name(a)}】与"
                                   f"【{self.snap.teacher_name(b)}】同时排在 "
                                   f"{_pos(e['day'], e['period'])}",
                        "day": e["day"], "period": e["period"], "entry_ids": [e.get("id")],
                    })
        return out

    def _mutex_course(self, entries) -> list[dict]:
        out = []
        by_class_day: dict[tuple[int, int], set[int]] = defaultdict(set)
        for e in entries:
            by_class_day[(e["class_id"], e["day"])].add(e["course_id"])
        for (cid, day), courses in by_class_day.items():
            for a in list(courses):
                for b in list(courses):
                    if a >= b:
                        continue
                    if self.snap.has_mutex_course(cid, a, b):
                        out.append({
                            "level": HARD, "type": "课程互斥冲突",
                            "message": f"【{self.snap.class_name(cid)}】在 {DAY_NAMES[day - 1]} 同时排了"
                                       f"互斥课程【{self.snap.course_name(a)}】与"
                                       f"【{self.snap.course_name(b)}】",
                            "day": day, "period": 0, "class_id": cid,
                        })
        return out

    def _hours(self, entries) -> list[dict]:
        out = []
        planned = Counter()
        for p in self.snap.plans:
            planned[(p["class_id"], p["course_id"])] += int(p["weekly_hours"] or 0)
        actual = Counter()
        for e in entries:
            actual[(e["class_id"], e["course_id"])] += 1
        for (cid, course_id), need in planned.items():
            got = actual.get((cid, course_id), 0)
            if got != need:
                out.append({
                    "level": HARD, "type": "课时数不守恒",
                    "message": f"【{self.snap.class_name(cid)}】{self.snap.course_name(course_id)} "
                               f"计划 {need} 节，实际已排 {got} 节（{got - need:+d}）",
                    "class_id": cid, "course_id": course_id,
                })
        return out

    def _double(self, entries) -> list[dict]:
        out = []
        for plan_id, length in self.snap.double_rules.items():
            plan = next((p for p in self.snap.plans if p["id"] == plan_id), None)
            if not plan:
                continue
            rows = [e for e in entries
                    if e["class_id"] == plan["class_id"] and e["course_id"] == plan["course_id"]]
            if not rows:
                continue
            if length < 2:
                continue
            # 是否存在同一半天内连续 length 节
            found = False
            by_day: dict[int, list[int]] = defaultdict(list)
            for e in rows:
                by_day[e["day"]].append(e["period"])
            for day, pers in by_day.items():
                pers.sort()
                for i in range(len(pers) - length + 1):
                    if all(pers[i + k] == pers[i] + k for k in range(length)):
                        found = True
                        break
                if found:
                    break
            if not found:
                out.append({
                    "level": SOFT, "type": "连堂规则未满足",
                    "message": f"【{self.snap.class_name(plan['class_id'])}】"
                               f"{self.snap.course_name(plan['course_id'])} 要求 {length} 节连排，"
                               f"当前课表中没有满足的连续时段",
                    "class_id": plan["class_id"], "course_id": plan["course_id"],
                })
        return out

    def _class_day_load(self, entries) -> list[dict]:
        out = []
        cnt: Counter = Counter()
        for e in entries:
            cnt[(e["class_id"], e["day"])] += 1
        for cid in self.snap.classes:
            maxd = self.snap.class_max_per_day(cid)
            counts = [cnt.get((cid, d), 0) for d in self.snap.days]
            for d in self.snap.days:
                n = cnt.get((cid, d), 0)
                if n > maxd:
                    out.append({
                        "level": SOFT, "type": "超出日课时上限",
                        "message": f"【{self.snap.class_name(cid)}】{DAY_NAMES[d - 1]} 排了 {n} 节，"
                                   f"超过偏好上限 {maxd} 节",
                        "day": d, "class_id": cid,
                    })
            if max(counts) - min(counts) > 3 and sum(counts) > 0:
                out.append({
                    "level": SOFT, "type": "周分布不均衡",
                    "message": f"【{self.snap.class_name(cid)}】每日课时差异较大："
                               + "、".join(f"{DAY_NAMES[d - 1]}{cnt.get((cid, d), 0)}节"
                                           for d in self.snap.days),
                    "class_id": cid,
                })
        return out

    # ------------------------------------------------------------------
    def summary(self, conflicts: list[dict]) -> dict:
        hard = [c for c in conflicts if c["level"] == HARD]
        soft = [c for c in conflicts if c["level"] == SOFT]
        by_type = Counter(c["type"] for c in conflicts)
        return {
            "hard": len(hard),
            "soft": len(soft),
            "total": len(conflicts),
            "by_type": dict(by_type),
        }

    def entry_conflicts(self, entries: list[dict], entry: dict) -> list[dict]:
        """拖拽调课时，针对单条记录做快速冲突检测。"""
        out = []
        snapped = [e for e in entries if e.get("id") != entry.get("id")]
        snapped.append(entry)
        for c in self.validate(snapped):
            if c["level"] != HARD:
                continue
            ids = c.get("entry_ids") or []
            if entry.get("id") in ids or c["type"] in ("课时数不守恒", "预排未落实"):
                if c["type"] == "课时数不守恒" and entry.get("id") not in ids:
                    continue
                out.append(c)
            else:
                # 位置型冲突：同位置即算
                if c.get("day") == entry.get("day") and c.get("period") == entry.get("period"):
                    out.append(c)
        return out
