"""
课表业务服务层。

封装：版本管理（创建/发布/回滚/对比）、条目移动与冲突检测、一键清空与撤销、
调课日志、统计报表数据汇总。UI 层只与本模块交互，不直接写 SQL。
"""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from datetime import datetime
from typing import Any

from .domain import DAY_NAMES, DataSnapshot
from .engine import Entry, ScheduleResult
from .validator import HARD, Validator


class ScheduleService:
    def __init__(self, db):
        self.db = db
        self._snap: DataSnapshot | None = None
        self._snap_term: int | None = None
        self._undo: list[tuple[int, list[dict]]] = []   # (version_id, 条目快照)
        self._entries_cache: dict[int, list[dict]] = {}

    # ------------------------------------------------------------------
    # 数据快照（写操作后需 invalidate）
    # ------------------------------------------------------------------
    def invalidate(self) -> None:
        self._snap = None
        self._entries_cache.clear()

    def snapshot(self, term_id: int | None = None) -> DataSnapshot:
        term = self.db.current_term() if term_id is None else self.db.q1(
            "SELECT * FROM term WHERE id=?", (term_id,))
        if term is None:
            raise RuntimeError("尚未创建学期")
        if self._snap is None or self._snap_term != term["id"]:
            self._snap = DataSnapshot(self.db, term["id"])
            self._snap_term = term["id"]
        return self._snap

    # ------------------------------------------------------------------
    # 版本
    # ------------------------------------------------------------------
    def create_version(self, name: str, note: str = "") -> int:
        term = self.db.current_term()
        vid = self.db.insert(
            "schedule_version",
            {"term_id": term["id"], "name": name, "status": "draft",
             "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "note": note},
        )
        self.db.log(vid, "创建版本", reason=note)
        return vid

    def save_result(self, version_id: int, result: ScheduleResult,
                    conflicts: list[dict] | None = None) -> None:
        """把排课结果写入指定版本（覆盖原有条目）。"""
        self.db.x("DELETE FROM schedule_entry WHERE version_id=?", (version_id,))
        rows = [
            (version_id, e.day, e.period, e.class_id, e.course_id, e.teacher_id, e.room_id,
             e.plan_id, e.week_parity, 1 if e.preassigned else 0, 0)
            for e in result.entries
        ]
        self.db.executemany(
            "INSERT INTO schedule_entry(version_id, day, period, class_id, course_id, teacher_id,"
            " room_id, plan_id, week_parity, locked, strong) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            rows,
        )
        report = result.to_report()
        if conflicts is not None:
            report["conflicts"] = conflicts
            report["conflict_summary"] = Validator(self.snapshot()).summary(conflicts)
        self.db.x(
            "UPDATE schedule_version SET soft_score=?, report=?, created_at=? WHERE id=?",
            (result.soft_score, json.dumps(report, ensure_ascii=False),
             datetime.now().strftime("%Y-%m-%d %H:%M:%S"), version_id),
        )
        self.db.log(version_id, "自动排课",
                    new_pos=f"已排 {result.placed_hours}/{result.total_hours} 节",
                    reason=f"耗时 {result.elapsed:.1f}s，软约束得分 {result.soft_score:.0f}")
        self._entries_cache.pop(version_id, None)

    def update_report(self, version_id: int, conflicts: list[dict]) -> None:
        ver = self.db.q1("SELECT report FROM schedule_version WHERE id=?", (version_id,))
        report = {}
        if ver and ver["report"]:
            try:
                report = json.loads(ver["report"])
            except Exception:
                report = {}
        report["conflicts"] = conflicts
        report["conflict_summary"] = Validator(self.snapshot()).summary(conflicts)
        self.db.x("UPDATE schedule_version SET report=? WHERE id=?",
                  (json.dumps(report, ensure_ascii=False), version_id))

    def version_report(self, version_id: int) -> dict:
        row = self.db.q1("SELECT report FROM schedule_version WHERE id=?", (version_id,))
        if not row or not row["report"]:
            return {}
        try:
            return json.loads(row["report"])
        except Exception:
            return {}

    def publish(self, version_id: int) -> None:
        ver = self.db.q1("SELECT * FROM schedule_version WHERE id=?", (version_id,))
        if not ver:
            return
        self.db.x("UPDATE schedule_version SET status='archived' WHERE term_id=? AND status='published'",
                  (ver["term_id"],))
        self.db.x("UPDATE schedule_version SET status='published', published_at=? WHERE id=?",
                  (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), version_id))
        self.db.log(version_id, "发布课表", reason="标记为已发布版本")
        self.db.warn(version_id, f"版本「{ver['name']}」已发布并锁定", level="info")

    def rollback(self, version_id: int) -> int:
        """回滚：以目标版本为蓝本生成新版本（保留历史，可追溯）。"""
        src = self.db.q1("SELECT * FROM schedule_version WHERE id=?", (version_id,))
        if not src:
            raise RuntimeError("版本不存在")
        new_id = self.create_version(
            f"回滚-{src['name']}", note=f"回滚自版本 #{version_id}")
        self.db.x(
            "INSERT INTO schedule_entry(version_id, day, period, class_id, course_id, teacher_id,"
            " room_id, plan_id, week_parity, locked, strong) "
            "SELECT ?, day, period, class_id, course_id, teacher_id, room_id, plan_id,"
            " week_parity, locked, strong FROM schedule_entry WHERE version_id=?",
            (new_id, version_id),
        )
        self.db.x("UPDATE schedule_version SET soft_score=?, report=? WHERE id=?",
                  (src["soft_score"], src["report"], new_id))
        self.db.log(new_id, "版本回滚", old_pos=f"版本#{version_id}", new_pos=f"版本#{new_id}",
                    reason=src["name"])
        self._entries_cache.pop(new_id, None)
        return new_id

    def compare(self, v1: int, v2: int) -> dict:
        e1 = self.entries(v1)
        e2 = self.entries(v2)
        snap = self.snapshot()

        def key(e):
            return (e["class_id"], e["day"], e["period"], e["course_id"], e["teacher_id"])

        s1 = {key(e) for e in e1}
        s2 = {key(e) for e in e2}
        only1 = s1 - s2
        only2 = s2 - s1
        same = s1 & s2

        def fmt(items):
            out = []
            for cid, day, per, course, tid in sorted(items)[:200]:
                out.append({
                    "class_name": snap.class_name(cid),
                    "course_name": snap.course_name(course),
                    "teacher_name": snap.teacher_name(tid),
                    "pos": f"{DAY_NAMES[day - 1]}第{per}节",
                })
            return out

        return {
            "same": len(same), "only_a": len(only1), "only_b": len(only2),
            "only_a_rows": fmt(only1), "only_b_rows": fmt(only2),
        }

    # ------------------------------------------------------------------
    # 条目
    # ------------------------------------------------------------------
    def entries(self, version_id: int, refresh: bool = False) -> list[dict]:
        if refresh or version_id not in self._entries_cache:
            self._entries_cache[version_id] = self.db.entries(version_id)
        return [dict(r) for r in self._entries_cache[version_id]]

    def _invalidate_entries(self, version_id: int) -> None:
        self._entries_cache.pop(version_id, None)

    def push_undo(self, version_id: int) -> None:
        snap = [dict(r) for r in self.db.entries(version_id)]
        self._undo.append((version_id, snap))
        if len(self._undo) > 30:
            self._undo.pop(0)

    def can_undo(self) -> bool:
        return bool(self._undo)

    def undo(self) -> bool:
        if not self._undo:
            return False
        version_id, snap = self._undo.pop()
        # 按原主键还原：先删除本次新增的行，再把保留行更新回快照状态。
        # 不能直接 DELETE 全部再 INSERT，否则自增 ID 会变化，界面正在拖拽的条目引用会失效。
        fields = ("version_id", "day", "period", "class_id", "course_id", "teacher_id",
                  "room_id", "plan_id", "week_parity", "locked", "strong")
        snapshot_ids = {e["id"] for e in snap}
        current_ids = {r["id"] for r in self.db.q(
            "SELECT id FROM schedule_entry WHERE version_id=?", (version_id,))}
        for eid in current_ids - snapshot_ids:
            self.db.delete("schedule_entry", eid)
        for e in snap:
            data = {k: e.get(k) for k in fields}
            if e["id"] in current_ids:
                self.db.update("schedule_entry", e["id"], data)
            else:
                self.db.insert("schedule_entry", {"id": e["id"], **data})
        self._invalidate_entries(version_id)
        self.db.log(version_id, "撤销操作", reason="恢复上一步课表状态")
        return True

    def check_move(self, version_id: int, entry: dict, day: int, period: int,
                   room_id: int | None = None) -> list[dict]:
        """检测把某条目移动到目标位置是否冲突（返回硬冲突列表）。"""
        probe = dict(entry)
        probe["day"] = day
        probe["period"] = period
        if room_id is not None:
            probe["room_id"] = room_id
        return Validator(self.snapshot()).entry_conflicts(self.entries(version_id), probe)

    def move_entry(self, version_id: int, entry_id: int, day: int, period: int,
                   room_id: int | None = None, strong: bool = False,
                   reason: str = "") -> list[dict]:
        """移动单条课到目标位置；返回本次产生的硬冲突（强排时非空）。"""
        entry = self.db.q1("SELECT * FROM schedule_entry WHERE id=?", (entry_id,))
        if not entry:
            return []
        conflicts = self.check_move(version_id, entry, day, period, room_id)
        old = f"{DAY_NAMES[entry['day'] - 1]}第{entry['period']}节"
        new = f"{DAY_NAMES[day - 1]}第{period}节"
        data = {"day": day, "period": period, "strong": 1 if (strong and conflicts) else 0}
        if room_id is not None:
            data["room_id"] = room_id
        self.push_undo(version_id)
        self.db.update("schedule_entry", entry_id, data)
        self._invalidate_entries(version_id)
        snap = self.snapshot()
        detail = (f"{snap.class_name(entry['class_id'])}·{snap.course_name(entry['course_id'])}"
                  f"({snap.teacher_name(entry['teacher_id'])})")
        self.db.log(version_id, "强排移动" if (strong and conflicts) else "拖拽移动",
                    old_pos=f"{detail} @ {old}", new_pos=f"{detail} @ {new}", reason=reason)
        if strong and conflicts:
            for c in conflicts:
                self.db.warn(version_id, f"强排警告：{detail} 移至 {new} → {c['message']}")
        return conflicts

    def swap_entries(self, version_id: int, id_a: int, id_b: int, strong: bool = False,
                     reason: str = "拖拽互换") -> list[dict]:
        a = self.db.q1("SELECT * FROM schedule_entry WHERE id=?", (id_a,))
        b = self.db.q1("SELECT * FROM schedule_entry WHERE id=?", (id_b,))
        if not a or not b:
            return []
        conflicts = self.check_move(version_id, a, b["day"], b["period"], b["room_id"])
        conflicts += self.check_move(version_id, b, a["day"], a["period"], a["room_id"])
        self.push_undo(version_id)
        self.db.update("schedule_entry", id_a,
                       {"day": b["day"], "period": b["period"], "room_id": b["room_id"],
                        "strong": 1 if conflicts and strong else a["strong"]})
        self.db.update("schedule_entry", id_b,
                       {"day": a["day"], "period": a["period"], "room_id": a["room_id"],
                        "strong": 1 if conflicts and strong else b["strong"]})
        self._invalidate_entries(version_id)
        self.db.log(version_id, "强排互换" if (conflicts and strong) else "拖拽互换",
                    old_pos=f"#{id_a} {DAY_NAMES[a['day'] - 1]}第{a['period']}节",
                    new_pos=f"#{id_b} {DAY_NAMES[b['day'] - 1]}第{b['period']}节", reason=reason)
        if conflicts and strong:
            for c in conflicts:
                self.db.warn(version_id, f"强排警告：互换 #{id_a}/#{id_b} → {c['message']}")
        return conflicts

    def add_entry(self, version_id: int, plan_id: int | None, class_id: int, course_id: int,
                  teacher_id: int | None, room_id: int | None, day: int, period: int,
                  strong: bool = False, reason: str = "待排池拖入",
                  week_parity: int = 0) -> tuple[int, list[dict]]:
        probe = {"version_id": version_id, "class_id": class_id, "course_id": course_id,
                 "teacher_id": teacher_id, "room_id": room_id, "day": day, "period": period,
                 "week_parity": week_parity, "plan_id": plan_id, "locked": 0, "strong": 0,
                 "id": None}
        conflicts = Validator(self.snapshot()).entry_conflicts(self.entries(version_id), probe)
        conflicts = [c for c in conflicts if c["type"] != "课时数不守恒"]
        self.push_undo(version_id)
        new_id = self.db.insert("schedule_entry", {
            "version_id": version_id, "day": day, "period": period, "class_id": class_id,
            "course_id": course_id, "teacher_id": teacher_id,             "room_id": room_id,
            "plan_id": plan_id, "week_parity": week_parity, "locked": 0,
            "strong": 1 if (strong and conflicts) else 0,
        })
        self._invalidate_entries(version_id)
        snap = self.snapshot()
        detail = f"{snap.class_name(class_id)}·{snap.course_name(course_id)}"
        self.db.log(version_id, "强排新增" if (strong and conflicts) else "新增排课",
                    new_pos=f"{detail} @ {DAY_NAMES[day - 1]}第{period}节", reason=reason)
        if strong and conflicts:
            for c in conflicts:
                self.db.warn(version_id, f"强排警告：{detail} → {c['message']}")
        return new_id, conflicts

    def delete_entry(self, version_id: int, entry_id: int, reason: str = "移除排课") -> None:
        entry = self.db.q1("SELECT * FROM schedule_entry WHERE id=?", (entry_id,))
        if not entry:
            return
        self.push_undo(version_id)
        self.db.delete("schedule_entry", entry_id)
        self._invalidate_entries(version_id)
        snap = self.snapshot()
        self.db.log(version_id, "取消排课",
                    old_pos=f"{snap.class_name(entry['class_id'])}·"
                            f"{snap.course_name(entry['course_id'])} @ "
                            f"{DAY_NAMES[entry['day'] - 1]}第{entry['period']}节",
                    reason=reason)

    def clear_scope(self, version_id: int, scope: str, ref_id: int) -> int:
        """一键清空某班级/教师/教室的全部课程（可按撤销恢复）。"""
        col = {"class": "class_id", "teacher": "teacher_id", "room": "room_id"}[scope]
        rows = self.db.q(f"SELECT * FROM schedule_entry WHERE version_id=? AND {col}=?",
                         (version_id, ref_id))
        if not rows:
            return 0
        self.push_undo(version_id)
        self.db.x(f"DELETE FROM schedule_entry WHERE version_id=? AND {col}=?",
                  (version_id, ref_id))
        self._invalidate_entries(version_id)
        snap = self.snapshot()
        self.db.log(version_id, f"一键清空({scope})",
                    old_pos=f"{snap.label(scope, ref_id)} 共 {len(rows)} 节",
                    reason="清空指定范围课表")
        return len(rows)

    def toggle_lock(self, version_id: int, entry_id: int) -> bool:
        entry = self.db.q1("SELECT locked FROM schedule_entry WHERE id=?", (entry_id,))
        if not entry:
            return False
        new = 0 if entry["locked"] else 1
        self.db.update("schedule_entry", entry_id, {"locked": new})
        self._invalidate_entries(version_id)
        self.db.log(version_id, "锁定课程" if new else "解锁课程",
                    new_pos=f"#{entry_id}", reason="")
        return bool(new)

    def set_entry_week(self, version_id: int, entry_id: int, week_parity: int) -> None:
        """把某节课标记为"每周"或某个循环周次（0=每周，1..N=循环周）。"""
        entry = self.db.q1("SELECT * FROM schedule_entry WHERE id=?", (entry_id,))
        if not entry:
            return
        self.db.update("schedule_entry", entry_id,
                       {"week_parity": max(0, int(week_parity))})
        self._invalidate_entries(version_id)
        snap = self.snapshot()
        label = "每周" if not week_parity else f"循环第{week_parity}周"
        self.db.log(version_id, "设置周次",
                    old_pos=f"#{entry_id}",
                    new_pos=f"{snap.class_name(entry['class_id'])}·"
                            f"{snap.course_name(entry['course_id'])} → {label}",
                    reason="多周循环课表标记")

    def lock_scope(self, version_id: int, scope: str, ref_id: int, locked: bool) -> int:
        col = {"class": "class_id", "teacher": "teacher_id", "room": "room_id"}[scope]
        n = self.db.scalar(
            f"SELECT COUNT(*) FROM schedule_entry WHERE version_id=? AND {col}=?",
            (version_id, ref_id))
        self.db.x(f"UPDATE schedule_entry SET locked=? WHERE version_id=? AND {col}=?",
                  (1 if locked else 0, version_id, ref_id))
        self._invalidate_entries(version_id)
        return int(n)

    def logs(self, version_id: int | None = None, limit: int = 500) -> list[dict]:
        if version_id:
            return self.db.q(
                "SELECT * FROM adjust_log WHERE version_id=? ORDER BY id DESC LIMIT ?",
                (version_id, limit))
        return self.db.q("SELECT * FROM adjust_log ORDER BY id DESC LIMIT ?", (limit,))

    def warnings(self, version_id: int | None = None, limit: int = 300) -> list[dict]:
        if version_id:
            return self.db.q(
                "SELECT * FROM warn_log WHERE version_id=? ORDER BY id DESC LIMIT ?",
                (version_id, limit))
        return self.db.q("SELECT * FROM warn_log ORDER BY id DESC LIMIT ?", (limit,))

    # ------------------------------------------------------------------
    # 统计
    # ------------------------------------------------------------------
    def teacher_stats(self, version_id: int) -> list[dict]:
        snap = self.snapshot()
        entries = self.entries(version_id)
        actual = Counter()
        per_day: dict[int, Counter] = defaultdict(Counter)
        for e in entries:
            if e["teacher_id"]:
                actual[e["teacher_id"]] += 1
                per_day[e["teacher_id"]][e["day"]] += 1
        planned = Counter()
        for p in snap.plans:
            for r in snap.plan_teachers.get(p["id"], []):
                planned[r["teacher_id"]] += int(r["hours"] or 0)
        rows = []
        for tid, t in snap.teachers.items():
            got = actual.get(tid, 0)
            need = planned.get(tid, 0)
            days = [per_day[tid][d] for d in snap.days]
            rows.append({
                "teacher_id": tid, "code": t["code"], "name": t["name"],
                "subject": t["subject"], "dept": t["dept"],
                "plan_hours": need, "scheduled": got, "unfilled": max(0, need - got),
                "load_rate": f"{got / need * 100:.0f}%" if need else "-",
                "max_day": max(days) if days else 0,
                "avg_day": f"{sum(days) / len(days):.1f}" if days else "0",
                "days_detail": " ".join(f"{DAY_NAMES[d - 1][1]}{per_day[tid][d]}" for d in snap.days),
            })
        rows.sort(key=lambda r: -r["scheduled"])
        return rows

    def class_stats(self, version_id: int) -> list[dict]:
        snap = self.snapshot()
        entries = self.entries(version_id)
        actual = Counter()
        for e in entries:
            actual[(e["class_id"], e["course_id"])] += 1
        rows = []
        for p in snap.plans:
            need = int(p["weekly_hours"] or 0)
            got = actual.get((p["class_id"], p["course_id"]), 0)
            teachers = "、".join(
                snap.teacher_name(r["teacher_id"]) for r in snap.plan_teachers.get(p["id"], []))
            rows.append({
                "class_name": snap.class_name(p["class_id"]),
                "course_name": snap.course_name(p["course_id"]),
                "teacher_name": teachers,
                "plan_hours": need, "scheduled": got,
                "diff": got - need,
                "rate": f"{got / need * 100:.0f}%" if need else "-",
                "class_id": p["class_id"], "course_id": p["course_id"],
            })
        rows.sort(key=lambda r: (r["class_name"], r["course_name"]))
        return rows

    def room_stats(self, version_id: int) -> list[dict]:
        snap = self.snapshot()
        entries = self.entries(version_id)
        used = Counter()
        for e in entries:
            if e["room_id"]:
                used[e["room_id"]] += 1
        total = len(snap.days) * snap.period_count
        rows = []
        for rid, r in snap.rooms.items():
            n = used.get(rid, 0)
            rows.append({
                "room_id": rid, "name": r["name"], "type": r["type"], "capacity": r["capacity"],
                "building": r["building"], "used": n, "total": total,
                "rate": f"{n / total * 100:.1f}%" if total else "0%",
                "rate_value": n / total if total else 0,
            })
        rows.sort(key=lambda r: -r["rate_value"])
        return rows

    def overview(self, version_id: int | None) -> dict:
        snap = self.snapshot()
        entries = self.entries(version_id) if version_id else []
        stats = {
            "classes": len(snap.classes),
            "teachers": len(snap.teachers),
            "rooms": len(snap.rooms),
            "courses": len(snap.courses),
            "students": self.db.scalar("SELECT COUNT(*) FROM student"),
            "plans": len(snap.plans),
            "plan_hours": sum(int(p["weekly_hours"] or 0) for p in snap.plans),
            "scheduled": len(entries),
        }
        stats["slots"] = len(snap.classes) * len(snap.days) * snap.period_count
        return stats
