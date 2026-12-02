"""课表网格构建工具（供界面渲染、Excel/PDF 导出、H5 页面共用）。"""
from __future__ import annotations

from collections import Counter, defaultdict

from .domain import DataSnapshot


def build_grid(snap: DataSnapshot, entries: list[dict], mode: str = "class",
               target_id: int | None = None, week: int = 0) -> dict[tuple[int, int], list[dict]]:
    """
    构建 (天, 节次) -> 课程条目列表 的网格。
    mode: class / teacher / room；target_id: 对应实体 id；week: 0=全部, 1=单周, 2=双周
    """
    grid: dict[tuple[int, int], list[dict]] = defaultdict(list)
    key = {"class": "class_id", "teacher": "teacher_id", "room": "room_id"}.get(mode, "class_id")
    for e in entries:
        # week=0 显示全部；week>0 显示该循环周次以及标记为"每周"的条目
        if week and e.get("week_parity", 0) not in (0, week):
            continue
        if target_id is not None and e.get(key) != target_id:
            continue
        grid[(e["day"], e["period"])].append(e)
    return grid


def cell_lines(snap: DataSnapshot, entry: dict, mode: str,
               show_teacher: bool = True, show_room: bool = True,
               show_class: bool = False) -> list[str]:
    """单元格显示内容（课程名 / 教师 / 教室 / 班级，可配置）。"""
    lines = [snap.course_name(entry["course_id"])]
    if mode != "teacher" and show_teacher:
        lines.append(snap.teacher_name(entry.get("teacher_id")))
    if mode != "room" and show_room:
        lines.append(snap.room_name(entry.get("room_id")))
    if mode != "class" and show_class:
        lines.append(snap.class_name(entry["class_id"]))
    return [x for x in lines if x]


def unplaced_lessons(snap: DataSnapshot, entries: list[dict], mode: str = "class",
                     target_id: int | None = None, term_id: int | None = None) -> list[dict]:
    """
    计算"待排课程池"：教学计划课时 - 已排课时，按 (班级, 课程, 教师) 汇总。
    """
    planned = Counter()
    info: dict[tuple, dict] = {}
    for p in snap.plans:
        if p["term_id"] != (term_id or snap.term_id):
            continue
        rows = snap.plan_teachers.get(p["id"], [])
        if not rows:
            key = (p["class_id"], p["course_id"], None, p["id"])
            planned[key] += int(p["weekly_hours"] or 0)
            info[key] = {"plan_id": p["id"], "class_id": p["class_id"],
                         "course_id": p["course_id"], "teacher_id": None}
        else:
            for r in rows:
                key = (p["class_id"], p["course_id"], r["teacher_id"], p["id"])
                planned[key] += int(r["hours"] or 0)
                info[key] = {"plan_id": p["id"], "class_id": p["class_id"],
                             "course_id": p["course_id"], "teacher_id": r["teacher_id"]}

    done = Counter()
    for e in entries:
        key = (e["class_id"], e["course_id"], e.get("teacher_id"), e.get("plan_id"))
        if key in planned:
            done[key] += 1
        else:  # 教师为空或 plan_id 缺失时做宽松匹配
            for k in planned:
                if k[0] == e["class_id"] and k[1] == e["course_id"]:
                    done[k] += 1
                    break

    out = []
    for key, need in planned.items():
        left = need - done.get(key, 0)
        if left <= 0:
            continue
        meta = info[key]
        if mode == "class" and target_id is not None and meta["class_id"] != target_id:
            continue
        if mode == "teacher" and target_id is not None and meta["teacher_id"] != target_id:
            continue
        if mode == "room":
            # 教室维度不提供待排池（教室由系统按类型自动匹配）
            continue
        out.append({
            **meta,
            "need": need,
            "left": left,
            "class_name": snap.class_name(meta["class_id"]),
            "course_name": snap.course_name(meta["course_id"]),
            "teacher_name": snap.teacher_name(meta["teacher_id"]),
            "color": snap.course_color(meta["course_id"]),
        })
    out.sort(key=lambda r: (r["class_name"], r["course_name"]))
    return out


def week_text(week: int) -> str:
    return {0: "全部周次", 1: "单周", 2: "双周"}.get(week, f"第{week}周")


def week_parity_of(week_no: int, cycle: int = 2) -> int:
    """自然周次 -> 循环周次标记（支持 2/3/4 周循环）。"""
    return ((week_no - 1) % max(1, cycle)) + 1


def week_options(term: dict | None) -> list[tuple[str, int]]:
    """根据学期的 week_cycle 生成周次下拉选项：(显示文字, 过滤值)。"""
    cycle = int((term or {}).get("week_cycle") or 1)
    opts: list[tuple[str, int]] = [("全部周次", 0)]
    if cycle >= 2:
        for w in range(1, cycle + 1):
            label = ("单周" if w == 1 else "双周") if cycle == 2 else f"循环第 {w} 周"
            opts.append((label, w))
    return opts
