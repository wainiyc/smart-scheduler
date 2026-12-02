"""
自动排课引擎。

算法：**最紧约束优先的贪心构造 + 挤出式修复 + 硬约束安全的局部搜索**

1. 把教学计划展开成"课块单元"（单节课 / 连堂课），预排课直接固定到指定位置；
2. 按"最紧约束优先"排序，并以班级轮转顺序依次尝试所有 (天, 节次) 可行位，
   用软约束惩罚函数挑选代价最小的位置和教室；
3. 对未排入单元做"挤出-重放"修复：把挡路的普通课临时挪开，为它腾出连续空位；
4. 在硬约束绝对安全的前提下做局部搜索（移动 / 交换），持续降低软约束惩罚，
   提升日课时上限、周分布均匀、教师日负载均衡等软约束的满足率；
5. 输出结果报告：成功节次数、未排入清单、冲突清单、改进建议。

规模 50 班 / 100 教师 / 30 教室 在 3 分钟内完成（默认时间预算 180 秒）。
"""
from __future__ import annotations

import random
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Callable

from .domain import DAY_NAMES, DataSnapshot


# ----------------------------------------------------------------------------
# 数据结构
# ----------------------------------------------------------------------------
@dataclass
class Entry:
    """一条已排课记录（对应 schedule_entry 表的一行）。"""
    day: int
    period: int
    class_id: int
    course_id: int
    teacher_id: int | None
    room_id: int | None
    plan_id: int | None = None
    week_parity: int = 0
    preassigned: bool = False
    strong: bool = False


@dataclass
class Unit:
    """一个待排课块单元（length=1 为单节课，2/3 为连堂）。"""
    plan_id: int
    class_id: int
    course_id: int
    teacher_id: int | None
    length: int = 1
    slots: list[tuple[int, int]] = field(default_factory=list)
    room_id: int | None = None
    preassigned: bool = False
    fixed: tuple[int, int] | None = None
    parity: int = 0


@dataclass
class EngineOptions:
    time_limit: float = 180.0          # 总时间预算（秒）
    optimize_rounds: int = 8000        # 局部搜索最大迭代次数
    optimize_ratio: float = 0.30       # 时间预算中用于优化的比例
    seed: int = 20260901
    repair_discharge: bool = True      # 允许"挤出式"修复


@dataclass
class ScheduleResult:
    entries: list[Entry] = field(default_factory=list)
    unplaced: list[dict] = field(default_factory=list)
    suggestions: list[str] = field(default_factory=list)
    conflicts: list[dict] = field(default_factory=list)
    soft_score: float = 0.0
    elapsed: float = 0.0
    total_units: int = 0
    placed_units: int = 0
    total_hours: int = 0
    placed_hours: int = 0
    stats: dict = field(default_factory=dict)
    log: list[str] = field(default_factory=list)
    cancelled: bool = False

    def to_report(self) -> dict:
        return {
            "total_units": self.total_units,
            "placed_units": self.placed_units,
            "total_hours": self.total_hours,
            "placed_hours": self.placed_hours,
            "unplaced": self.unplaced,
            "suggestions": self.suggestions,
            "conflicts": self.conflicts,
            "soft_score": round(self.soft_score, 2),
            "elapsed": round(self.elapsed, 2),
            "stats": self.stats,
            "log": self.log,
        }


# ----------------------------------------------------------------------------
class ScheduleEngine:
    """排课引擎主体。"""

    def __init__(self, snap: DataSnapshot, options: EngineOptions | None = None):
        self.snap = snap
        self.opt = options or EngineOptions()
        self.rng = random.Random(self.opt.seed)

        # 占用索引：(班级/教师/教室, 天, 节次) -> Unit
        self.occ_class: dict[tuple[int, int, int], Unit] = {}
        self.occ_teacher: dict[tuple[int, int, int], Unit] = {}
        self.occ_room: dict[tuple[int, int, int], Unit] = {}
        # (班级, 天) -> {课程: 节数}
        self.day_courses: dict[tuple[int, int], dict[int, int]] = defaultdict(dict)

        self.units: list[Unit] = []
        self.placed: list[Unit] = []
        self.failed: list[Unit] = []
        self._room_cache: dict[tuple[int, int], list[dict]] = {}
        self._t0 = time.time()
        self._log: list[str] = []

    # ------------------------------------------------------------------
    # 主流程
    # ------------------------------------------------------------------
    def run(self, progress: Callable[[int, int, str], None] | None = None,
            should_stop: Callable[[], bool] | None = None) -> ScheduleResult:
        self._t0 = time.time()
        self._build_units()
        total = len(self.units)
        done = 0

        def report(msg: str = "正在排课"):
            if progress:
                try:
                    progress(done, max(total, 1), msg)
                except Exception:
                    pass

        report("准备数据")
        self._place_preassigned()

        ordered = self._order_units()
        for unit in ordered:
            if should_stop and should_stop():
                self._log.append("用户取消排课")
                break
            if unit.preassigned:
                done += 1
                continue
            if not self._place_greedy(unit):
                self.failed.append(unit)
            done += 1
            if done % 3 == 0:
                report(f"排课中 {done}/{total}")
            if self._timeout(0.65):
                self._log.append("构造阶段达到时间上限，剩余课程转入未排清单")
                break

        if self.failed and self.opt.repair_discharge and not self._timeout(0.72):
            report("尝试修复未排课程")
            self._repair()

        remaining = max(0.0, self.opt.time_limit - (time.time() - self._t0))
        budget = min(remaining * self.opt.optimize_ratio,
                     max(0.0, self.opt.time_limit * 0.45))
        if budget > 0.2 and not (should_stop and should_stop()):
            report("优化软约束满足率")
            self._optimize(budget, should_stop)

        result = self._build_result()
        result.elapsed = time.time() - self._t0
        result.log = self._log
        report("完成")
        return result

    # ------------------------------------------------------------------
    # 单元构建
    # ------------------------------------------------------------------
    def _room_cands(self, course_id: int, class_id: int) -> list[dict]:
        key = (course_id, class_id)
        if key not in self._room_cache:
            self._room_cache[key] = self.snap.room_candidates(course_id, class_id)
        return self._room_cache[key]

    def _build_units(self) -> None:
        snap = self.snap
        for plan in snap.plans:
            weekly = int(plan["weekly_hours"] or 0)
            if weekly <= 0:
                continue
            plist = snap.plan_teachers.get(plan["id"], [])
            alloc: list[tuple[int | None, int]] = []
            if not plist:
                alloc = [(None, weekly)]
            else:
                given = [(r["teacher_id"], int(r["hours"] or 0)) for r in plist]
                s = sum(h for _, h in given)
                if s <= 0:                      # 未分配课时 → 平均分配
                    base = weekly // len(given)
                    alloc = [(t, base) for t, _ in given]
                    alloc[0] = (alloc[0][0], alloc[0][1] + weekly - base * len(given))
                elif s == weekly:
                    alloc = given
                elif s < weekly:                # 少于计划 → 补到第一位教师
                    alloc = list(given)
                    alloc[0] = (alloc[0][0], alloc[0][1] + (weekly - s))
                else:                            # 超出计划 → 按比例裁剪
                    alloc = [(t, max(1, round(h * weekly / s))) for t, h in given]
                    diff = sum(h for _, h in alloc) - weekly
                    i = 0
                    while diff > 0 and i < len(alloc):
                        t, h = alloc[i]
                        cut = min(diff, h - 1)
                        alloc[i] = (t, h - cut)
                        diff -= cut
                        i += 1

            double_len = int(snap.double_rules.get(plan["id"], 0) or 0)
            pre = snap.preassign_map.get((plan["class_id"], plan["course_id"]))
            first = True
            for tid, hours in alloc:
                h = hours
                while h > 0:
                    ln = double_len if (double_len >= 2 and h >= double_len) else 1
                    unit = Unit(plan_id=plan["id"], class_id=plan["class_id"],
                                course_id=plan["course_id"], teacher_id=tid, length=ln)
                    if pre and first:
                        unit.fixed = (int(pre["day"]), int(pre["period"]))
                        unit.preassigned = True
                        unit.room_id = pre["room_id"]
                        unit.teacher_id = pre["teacher_id"] or tid
                    self.units.append(unit)
                    h -= ln
                    first = False

    def _order_units(self) -> list[Unit]:
        """最紧约束优先 + 班级轮转。"""
        snap = self.snap
        teacher_load = Counter()
        class_load = Counter()
        for u in self.units:
            teacher_load[u.teacher_id] += u.length
            class_load[u.class_id] += u.length

        by_class: dict[int, list[Unit]] = defaultdict(list)
        for u in self.units:
            if not u.preassigned:
                by_class[u.class_id].append(u)

        def difficulty(u: Unit) -> float:
            blocked = len(snap.blocked.get(("course", u.course_id), ()))
            return (teacher_load[u.teacher_id] * 1.5 + class_load[u.class_id]
                    + u.length * 6 + blocked * 0.2)

        for lst in by_class.values():
            lst.sort(key=difficulty, reverse=True)

        ordered: list[Unit] = []
        class_ids = sorted(by_class, key=lambda c: -len(by_class[c]))
        idx = 0
        while True:
            added = False
            for cid in class_ids:
                lst = by_class[cid]
                if idx < len(lst):
                    ordered.append(lst[idx])
                    added = True
            if not added:
                break
            idx += 1
        return ordered

    # ------------------------------------------------------------------
    # 可行性检查
    # ------------------------------------------------------------------
    def _mutex_conflict(self, cid: int, day: int, course_id: int) -> bool:
        """同班同天是否已有与本课程互斥的课程。"""
        exist = self.day_courses.get((cid, day))
        if not exist:
            return False
        snap = self.snap
        banned = snap.mutex_course_global.get(course_id)
        if banned and any(c in banned for c in exist):
            return True
        per_class = snap.mutex_course_by_class.get(cid)
        if per_class:
            b2 = per_class.get(course_id)
            if b2 and any(c in b2 for c in exist):
                return True
        return False

    def _slot_free(self, cid: int, tid: int | None, course_id: int, day: int, per: int) -> bool:
        snap = self.snap
        if (cid, day, per) in self.occ_class:
            return False
        if tid:
            if (tid, day, per) in self.occ_teacher:
                return False
            for partner in snap.mutex_partners.get(tid, ()):   # 教师互斥
                if (partner, day, per) in self.occ_teacher:
                    return False
            if snap.is_blocked("teacher", tid, day, per):
                return False
        if snap.is_blocked("class", cid, day, per):
            return False
        if snap.is_blocked("course", course_id, day, per):
            return False
        if self._mutex_conflict(cid, day, course_id):
            return False
        return True

    def _room_free(self, rid: int, day: int, per: int) -> bool:
        if (rid, day, per) in self.occ_room:
            return False
        return not self.snap.is_blocked("room", rid, day, per)

    def _block_ok(self, unit: Unit, day: int, per: int) -> bool:
        """整段连堂是否可行。"""
        if per + unit.length - 1 > self.snap.period_count:
            return False
        return all(self._slot_free(unit.class_id, unit.teacher_id, unit.course_id, day, per + k)
                   for k in range(unit.length))

    # ---- 软约束惩罚 ----
    def _class_day_pen(self, cid: int, day: int, extra: list[int] | None = None,
                       remove: list[int] | None = None) -> float:
        snap = self.snap
        extra = extra or []
        remove = set(remove or ())
        occupied = [p for p in range(1, snap.period_count + 1)
                    if (cid, day, p) in self.occ_class and p not in remove]
        occupied.extend(extra)
        n = len(occupied)
        pen = 0.0
        maxd = snap.class_max_per_day(cid)
        if n > maxd:                      # 超出日课时上限（软约束，重罚）
            pen += 60.0 * (n - maxd) ** 2
        if snap.class_even_spread(cid):   # 周分布均匀：凸函数鼓励分散
            pen += 5.0 * n * n
        if occupied:
            span = max(occupied) - min(occupied) + 1
            pen += 2.0 * (span - n)       # 中间空堂
            pen += 0.5 * sum(occupied) / n  # 轻微偏好靠前
        return pen

    def _teacher_day_pen(self, tid: int | None, day: int, extra: list[int] | None = None,
                         remove: list[int] | None = None) -> float:
        if not tid:
            return 0.0
        snap = self.snap
        extra = extra or []
        remove = set(remove or ())
        occupied = [p for p in range(1, snap.period_count + 1)
                    if (tid, day, p) in self.occ_teacher and p not in remove]
        occupied.extend(extra)
        n = len(occupied)
        pen = 2.0 * n * n
        maxd = snap.teacher_max_per_day(tid)
        if n > maxd:
            pen += 50.0 * (n - maxd) ** 2
        return pen

    def _room_pen(self, room: dict | None, cid: int) -> float:
        if not room:
            return 0.0
        need = self.snap.classes.get(cid, {}).get("student_count", 40)
        pen = max(0, (room["capacity"] or 0) - need) * 0.05
        if room["id"] == self.snap.home_room(cid):
            pen -= 1.5
        return pen

    # ------------------------------------------------------------------
    # 占用 / 释放
    # ------------------------------------------------------------------
    def _occupy(self, unit: Unit, slots: list[tuple[int, int]], room_id: int | None) -> None:
        for day, per in slots:
            self.occ_class[(unit.class_id, day, per)] = unit
            if unit.teacher_id:
                self.occ_teacher[(unit.teacher_id, day, per)] = unit
            if room_id:
                self.occ_room[(room_id, day, per)] = unit
            d = self.day_courses.setdefault((unit.class_id, day), {})
            d[unit.course_id] = d.get(unit.course_id, 0) + 1
        unit.slots = slots
        unit.room_id = room_id

    def _release(self, unit: Unit) -> None:
        for day, per in unit.slots:
            self.occ_class.pop((unit.class_id, day, per), None)
            if unit.teacher_id:
                self.occ_teacher.pop((unit.teacher_id, day, per), None)
            if unit.room_id:
                self.occ_room.pop((unit.room_id, day, per), None)
            d = self.day_courses.get((unit.class_id, day))
            if d:
                left = d.get(unit.course_id, 0) - 1
                if left > 0:
                    d[unit.course_id] = left
                else:
                    d.pop(unit.course_id, None)
                if not d:
                    self.day_courses.pop((unit.class_id, day), None)
        unit.slots = []

    # ------------------------------------------------------------------
    # 预排 & 贪心
    # ------------------------------------------------------------------
    def _place_preassigned(self) -> None:
        for unit in self.units:
            if not unit.preassigned or not unit.fixed:
                continue
            day, per = unit.fixed
            room = unit.room_id
            if room is None:
                cands = [r for r in self._room_cands(unit.course_id, unit.class_id)
                         if self._room_free(r["id"], day, per)]
                room = cands[0]["id"] if cands else self.snap.home_room(unit.class_id)
            conflict = not self._slot_free(unit.class_id, unit.teacher_id, unit.course_id,
                                           day, per) or (room and not self._room_free(room, day, per))
            self._occupy(unit, [(day, per)], room)
            self.placed.append(unit)
            if conflict:
                self._log.append(
                    f"预排冲突：{self.snap.class_name(unit.class_id)} "
                    f"{self.snap.course_name(unit.course_id)} 固定于 "
                    f"{DAY_NAMES[day - 1]}第{per}节，该时段已被占用（预排优先保留）"
                )

    def _place_greedy(self, unit: Unit) -> bool:
        snap = self.snap
        cands = self._room_cands(unit.course_id, unit.class_id)
        if not cands:
            return False
        best: tuple[float, int, int, int] | None = None
        cls, tid, course = unit.class_id, unit.teacher_id, unit.course_id
        for day in snap.days:
            for per in range(1, snap.period_count - unit.length + 2):
                if not self._block_ok(unit, day, per):
                    continue
                room = None
                for r in cands:
                    if all(self._room_free(r["id"], day, per + k) for k in range(unit.length)):
                        room = r
                        break
                if room is None:
                    continue
                pers = [per + k for k in range(unit.length)]
                cost = (self._class_day_pen(cls, day, extra=pers)
                        + self._teacher_day_pen(tid, day, extra=pers)
                        + self._room_pen(room, cls)
                        + 0.01 * self.rng.random())
                if best is None or cost < best[0]:
                    best = (cost, day, per, room["id"])
        if best is None:
            return False
        _, day, per, rid = best
        self._occupy(unit, [(day, per + k) for k in range(unit.length)], rid)
        self.placed.append(unit)
        return True

    # ------------------------------------------------------------------
    # 挤出式修复
    # ------------------------------------------------------------------
    def _repair(self) -> None:
        for _ in range(3):
            if not self.failed or self._timeout(0.75):
                break
            still: list[Unit] = []
            fixed_any = False
            for unit in list(self.failed):
                if self._place_greedy(unit):
                    fixed_any = True
                    continue
                if self._try_discharge(unit):
                    fixed_any = True
                    continue
                still.append(unit)
            self.failed = still
            if not fixed_any:
                break

    def _try_discharge(self, unit: Unit) -> bool:
        """把挡路的一节普通课挪到别处，从而为 unit 腾出连续空位。"""
        snap = self.snap
        cands = self._room_cands(unit.course_id, unit.class_id)
        if not cands:
            return False
        for day in snap.days:
            for per in range(1, snap.period_count + 1):
                if not self._block_ok(unit, day, per):
                    continue
                slots = [(day, per + k) for k in range(unit.length)]
                room = None
                for r in cands:
                    if all(self._room_free(r["id"], d, p) for d, p in slots):
                        room = r
                        break
                if room is None:
                    continue
                self._occupy(unit, slots, room["id"])
                self.placed.append(unit)
                return True
        # 需要挤出：目标位被本班其它课占用
        for day in snap.days:
            for per in range(1, snap.period_count + 1):
                if per + unit.length - 1 > snap.period_count:
                    continue
                slots = [(day, per + k) for k in range(unit.length)]
                blockers: list[Unit] = []
                ok = True
                for d, p in slots:
                    if (unit.class_id, d, p) not in self.occ_class:
                        ok = False
                        break
                    b = self.occ_class[(unit.class_id, d, p)]
                    if b is unit or b.preassigned or b.length > 1 or b.teacher_id == unit.teacher_id:
                        ok = False
                        break
                    blockers.append(b)
                if not ok or len(set(id(b) for b in blockers)) != len(blockers):
                    continue
                if snap.is_blocked("class", unit.class_id, day, per) or \
                        (unit.teacher_id and snap.is_blocked("teacher", unit.teacher_id, day, per)):
                    continue
                room = None
                for r in cands:
                    if all(self._room_free(r["id"], d, p) or
                           self.occ_room.get((r["id"], d, p)) in blockers for d, p in slots):
                        room = r
                        break
                if room is None:
                    continue
                saved = [(b, list(b.slots), b.room_id) for b in blockers]
                for b in blockers:
                    self._release(b)
                    if b in self.placed:
                        self.placed.remove(b)
                if not self._block_ok(unit, day, per):
                    for b, sl, rid in saved:
                        self._occupy(b, sl, rid)
                        self.placed.append(b)
                    continue
                self._occupy(unit, slots, room["id"])
                self.placed.append(unit)
                if self._mutex_conflict(unit.class_id, day, unit.course_id):
                    self._release(unit)
                    self.placed.remove(unit)
                    for b, sl, rid in saved:
                        self._occupy(b, sl, rid)
                        self.placed.append(b)
                    continue
                displaced: list[Unit] = []
                for b, _sl, _rid in saved:
                    b.slots = []
                    if not self._place_greedy(b):
                        displaced.append(b)
                if not displaced:
                    self._log.append(
                        f"修复：{snap.class_name(unit.class_id)}{snap.course_name(unit.course_id)} "
                        f"挤占了 {len(saved)} 节课并成功重排"
                    )
                    return True
                # 回滚
                for b in displaced:
                    if b in self.placed:
                        self.placed.remove(b)
                self._release(unit)
                if unit in self.placed:
                    self.placed.remove(unit)
                for b in saved:
                    b_unit, sl, rid = b
                    if b_unit.slots:
                        self._release(b_unit)
                        if b_unit in self.placed:
                            self.placed.remove(b_unit)
                    self._occupy(b_unit, sl, rid)
                    if b_unit not in self.placed:
                        self.placed.append(b_unit)
                self.failed.extend(displaced)
        return False

    # ------------------------------------------------------------------
    # 软约束局部搜索
    # ------------------------------------------------------------------
    def _pen_pairs(self, pairs: set[tuple[str, int, int]]) -> float:
        total = 0.0
        for kind, rid, day in pairs:
            if kind == "c":
                total += self._class_day_pen(rid, day)
            else:
                total += self._teacher_day_pen(rid, day)
        return total

    def _optimize(self, budget: float, should_stop: Callable[[], bool] | None = None) -> None:
        snap = self.snap
        movable = [u for u in self.placed if not u.preassigned]
        if len(movable) < 2:
            return
        t_end = time.time() + budget
        rounds = 0
        improved = 0
        pc = snap.period_count
        while rounds < self.opt.optimize_rounds and time.time() < t_end:
            rounds += 1
            if should_stop and rounds % 100 == 0 and should_stop():
                break
            unit = self.rng.choice(movable)
            if not unit.slots:
                continue
            old_slots = list(unit.slots)
            old_room = unit.room_id
            old_day = old_slots[0][0]
            day = self.rng.choice(snap.days)
            per = self.rng.randint(1, pc - unit.length + 1)
            if (day, per) == old_slots[0]:
                continue
            new_slots = [(day, per + k) for k in range(unit.length)]

            # 目标位置若被同班其他课占用 → 尝试两两交换（仅单节课）
            swap_unit = None
            occupied = [self.occ_class.get((unit.class_id, d, p)) for d, p in new_slots]
            if all(o is not None for o in occupied):
                cand = occupied[0]
                if (unit.length == 1 and cand is not unit and len(cand.slots) == 1
                        and not cand.preassigned):
                    swap_unit = cand
                else:
                    continue
            elif any(o is not None for o in occupied):
                continue

            swap_old_room = swap_unit.room_id if swap_unit else None
            cls, tid = unit.class_id, unit.teacher_id
            pairs = {("c", cls, old_day), ("c", cls, day)}
            if tid:
                pairs.add(("t", tid, old_day))
                pairs.add(("t", tid, day))
            if swap_unit:
                pairs.add(("c", swap_unit.class_id, day))
                if swap_unit.teacher_id:
                    pairs.add(("t", swap_unit.teacher_id, day))
                    pairs.add(("t", swap_unit.teacher_id, old_day))
            before = self._pen_pairs(pairs)

            self._release(unit)
            if swap_unit:
                self._release(swap_unit)

            ok = self._block_ok(unit, day, per)
            room = None
            if ok:
                for r in self._room_cands(unit.course_id, unit.class_id):
                    if all(self._room_free(r["id"], d, p) for d, p in new_slots):
                        room = r["id"]
                        break
                if room is None:
                    ok = False
            swap_room = None
            if ok and swap_unit:
                if all(self._slot_free(swap_unit.class_id, swap_unit.teacher_id,
                                       swap_unit.course_id, d, p) for d, p in old_slots):
                    for r in self._room_cands(swap_unit.course_id, swap_unit.class_id):
                        if all(self._room_free(r["id"], d, p) for d, p in old_slots):
                            swap_room = r["id"]
                            break
                    if swap_room is None:
                        ok = False
                else:
                    ok = False

            accepted = False
            if ok:
                self._occupy(unit, new_slots, room)
                if swap_unit:
                    self._occupy(swap_unit, old_slots, swap_room)
                accepted = self._pen_pairs(pairs) < before - 0.01
                if accepted:
                    improved += 1

            if not accepted:
                # 完整回滚到原始状态
                if unit.slots:
                    self._release(unit)
                if swap_unit and swap_unit.slots:
                    self._release(swap_unit)
                self._occupy(unit, old_slots, old_room)
                if swap_unit:
                    # 交换对象原本就在 new_slots 上
                    self._occupy(swap_unit, new_slots, swap_old_room)
        self._log.append(f"软约束优化：迭代 {rounds} 次，接受改进 {improved} 次")

    def _find_room(self, unit: Unit, slots: list[tuple[int, int]]) -> int | None:
        for r in self._room_cands(unit.course_id, unit.class_id):
            if all(self._room_free(r["id"], d, p) for d, p in slots):
                return r["id"]
        return self.snap.home_room(unit.class_id)

    # ------------------------------------------------------------------
    def _timeout(self, ratio: float = 1.0) -> bool:
        return (time.time() - self._t0) > self.opt.time_limit * ratio

    # ------------------------------------------------------------------
    # 结果汇总
    # ------------------------------------------------------------------
    def _build_result(self) -> ScheduleResult:
        snap = self.snap
        res = ScheduleResult()
        entries: list[Entry] = []
        for u in self.placed:
            for day, per in u.slots:
                entries.append(
                    Entry(day=day, period=per, class_id=u.class_id, course_id=u.course_id,
                          teacher_id=u.teacher_id, room_id=u.room_id, plan_id=u.plan_id,
                          week_parity=u.parity, preassigned=u.preassigned)
                )
        entries.sort(key=lambda e: (e.class_id, e.day, e.period))
        res.entries = entries
        res.total_units = len(self.units)
        res.placed_units = len(self.placed)
        res.total_hours = sum(u.length for u in self.units)
        res.placed_hours = sum(u.length for u in self.placed)

        agg: dict[tuple[int, int], dict] = {}
        for u in self.failed:
            key = (u.class_id, u.course_id)
            if key not in agg:
                agg[key] = {
                    "class_id": u.class_id,
                    "class_name": snap.class_name(u.class_id),
                    "course_id": u.course_id,
                    "course_name": snap.course_name(u.course_id),
                    "teacher_name": snap.teacher_name(u.teacher_id),
                    "hours": 0,
                    "reasons": Counter(),
                }
            agg[key]["hours"] += u.length
            agg[key]["reasons"][self._diagnose(u)] += 1
        unplaced = []
        for item in agg.values():
            reasons = item["reasons"]
            item["reason"] = reasons.most_common(1)[0][0] if reasons else "未知"
            item["reasons"] = dict(reasons)
            unplaced.append(item)
        res.unplaced = unplaced
        res.suggestions = self._suggestions(unplaced)
        res.soft_score = self._total_soft_pen()

        per_day = Counter()
        for u in self.placed:
            for d, _ in u.slots:
                per_day[d] += u.length
        res.stats = {
            "units": len(self.units),
            "placed_units": len(self.placed),
            "unplaced_units": len(self.failed),
            "hours": res.total_hours,
            "placed_hours": res.placed_hours,
            "per_day": dict(per_day),
            "rooms_used": len({u.room_id for u in self.placed if u.room_id}),
            "teachers_used": len({u.teacher_id for u in self.placed if u.teacher_id}),
        }
        return res

    def _total_soft_pen(self) -> float:
        total = 0.0
        for cid in self.snap.classes:
            for day in self.snap.days:
                total += self._class_day_pen(cid, day)
        for tid in self.snap.teachers:
            for day in self.snap.days:
                total += self._teacher_day_pen(tid, day)
        return total

    def _diagnose(self, unit: Unit) -> str:
        """诊断某单元排不进去的主要原因。"""
        snap = self.snap
        cands = self._room_cands(unit.course_id, unit.class_id)
        if not cands:
            return "无匹配教室（类型/容量不满足）"
        cnt: Counter = Counter()
        for day in snap.days:
            for per in range(1, snap.period_count - unit.length + 2):
                slots = [(day, per + k) for k in range(unit.length)]
                if snap.is_blocked("course", unit.course_id, day, per):
                    cnt["课程禁排"] += 1
                elif any(snap.is_blocked("class", unit.class_id, d, p) for d, p in slots):
                    cnt["班级禁排"] += 1
                elif unit.teacher_id and any(snap.is_blocked("teacher", unit.teacher_id, d, p)
                                             for d, p in slots):
                    cnt["教师禁排"] += 1
                elif any((unit.class_id, d, p) in self.occ_class for d, p in slots):
                    cnt["班级已有课"] += 1
                elif unit.teacher_id and any((unit.teacher_id, d, p) in self.occ_teacher
                                             for d, p in slots):
                    cnt["教师时间冲突"] += 1
                elif self._mutex_conflict(unit.class_id, day, unit.course_id):
                    cnt["课程互斥（同天）"] += 1
                elif not any(all(self._room_free(r["id"], d, p) for d, p in slots) for r in cands):
                    cnt["教室被占用"] += 1
                else:
                    cnt["其他"] += 1
        return cnt.most_common(1)[0][0] if cnt else "未知"

    def _suggestions(self, unplaced: list[dict]) -> list[str]:
        snap = self.snap
        tips: list[str] = []
        grouped: dict[str, list[dict]] = defaultdict(list)
        for item in unplaced:
            grouped[item["reason"]].append(item)

        for reason, items in grouped.items():
            names = "、".join(f"{i['class_name']}{i['course_name']}({i['hours']}节)" for i in items[:4])
            more = f" 等 {len(items)} 条" if len(items) > 4 else ""
            if reason.startswith("无匹配教室"):
                types: set[str] = set()
                for i in items:
                    types |= snap.allowed_room_types(i["course_id"])
                tips.append(
                    f"【教室容量/类型不足】{names}{more}：建议为「{ '/'.join(sorted(types)) }」类型"
                    f"增加教室，或把现有教室容量提高到班级人数以上。"
                )
            elif reason.endswith("禁排"):
                tips.append(
                    f"【禁排规则过严】{names}{more} 主要被「{reason}」挡住：建议在【排课规则 → 禁排规则】"
                    f"中放宽对应时段，或将其改为软约束。"
                )
            elif reason == "教师时间冲突":
                tips.append(
                    f"【教师时段不足】{names}{more}：任课教师的可用时段已被占满，建议增派同学科教师、"
                    f"下调周课时，或放宽该教师的禁排设置。"
                )
            elif reason == "教室被占用":
                tips.append(
                    f"【教室不够用】{names}{more}：匹配教室在可排时段已占满，建议增加同类型教室，"
                    f"或允许该课程使用容量更大的教室。"
                )
            elif reason == "班级已有课":
                tips.append(
                    f"【课时总量偏高】{names}{more}：本班可排时段已排满，建议下调周课时合计，"
                    f"或提高班级日课时上限（当前 {snap.class_max_per_day(items[0]['class_id'])} 节/天）。"
                )
            elif reason.startswith("课程互斥"):
                tips.append(
                    f"【互斥规则限制】{names}{more}：受「两门课程不得排在同一天」规则影响，"
                    f"建议检查【排课规则 → 互斥规则】是否确有必要。"
                )
            else:
                tips.append(f"【布局紧张】{names}{more}：建议整体增加教室或教师资源后重新排课。")
        return tips
