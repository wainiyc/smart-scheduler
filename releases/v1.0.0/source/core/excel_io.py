"""
Excel 导入导出模块（openpyxl）。

功能：
    * 课表导出（班级/教师/教室维度，单文件单 Sheet）
    * 全校批量导出（多 Sheet 或分文件）
    * 统计报表多 Sheet 导出
    * 基础数据导入模板生成 / 批量导入（教师、班级、学生、课程、教室、教学计划、年级、作息）
"""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Iterable

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from .domain import DAY_NAMES, DataSnapshot, ROOM_TYPES, COURSE_TYPES
from .grid import build_grid, cell_lines

HEADER_FILL = PatternFill("solid", fgColor="24405C")
HEADER_FONT = Font(name="微软雅黑", size=10, bold=True, color="FFFFFF")
TITLE_FONT = Font(name="微软雅黑", size=16, bold=True, color="1F2937")
SUB_FONT = Font(name="微软雅黑", size=9, color="6B7280")
BODY_FONT = Font(name="微软雅黑", size=9, color="1F2937")
THIN = Side(style="thin", color="D6DEE8")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
CENTER = Alignment(horizontal="center", vertical="center", wrap_text=True)


def _tint(hex_color: str, ratio: float = 0.85) -> str:
    """把课程色与白色混合，得到用于单元格底色的浅色。"""
    try:
        h = hex_color.lstrip("#")
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    except Exception:
        r, g, b = 91, 143, 249
    mix = lambda c: int(c + (255 - c) * ratio)
    return f"{mix(r):02X}{mix(g):02X}{mix(b):02X}"


# ----------------------------------------------------------------------------
# 通用
# ----------------------------------------------------------------------------
def export_rows(path: str | Path, sheet_name: str, headers: list[str], rows: Iterable[Iterable],
                title: str | None = None, widths: list[int] | None = None) -> Path:
    """把二维数据导出成风格统一的 Excel 表。"""
    wb = Workbook()
    ws = wb.active
    ws.title = re.sub(r"[\[\]\*\?/\\:]", "_", sheet_name)[:28] or "Sheet1"
    start = 1
    if title:
        ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=max(len(headers), 1))
        ws.cell(row=1, column=1, value=title).font = TITLE_FONT
        ws.cell(row=1, column=1).alignment = CENTER
        ws.row_dimensions[1].height = 30
        start = 2
    for j, h in enumerate(headers, 1):
        c = ws.cell(row=start, column=j, value=h)
        c.fill = HEADER_FILL
        c.font = HEADER_FONT
        c.alignment = CENTER
        c.border = BORDER
    ws.row_dimensions[start].height = 24
    for i, row in enumerate(rows, start + 1):
        for j, v in enumerate(row, 1):
            c = ws.cell(row=i, column=j, value="" if v is None else v)
            c.font = BODY_FONT
            c.alignment = CENTER
            c.border = BORDER
            if (i - start) % 2 == 0:
                c.fill = PatternFill("solid", fgColor="F7F9FC")
    for j in range(1, len(headers) + 1):
        ws.column_dimensions[get_column_letter(j)].width = (
            widths[j - 1] if widths and j - 1 < len(widths) else 16)
    ws.freeze_panes = ws.cell(row=start + 1, column=1)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(path))
    return Path(path)


# ----------------------------------------------------------------------------
# 课表导出
# ----------------------------------------------------------------------------
def _fill_sheet(ws, snap: DataSnapshot, entries: list[dict], mode: str, target_id: int | None,
                week: int, template: dict, subtitle: str, sheet_name: str | None = None) -> None:
    show_teacher = template.get("show_teacher", True)
    show_room = template.get("show_room", True)
    show_class = template.get("show_class", False)
    title = template.get("title", "{name}课表").format(name=sheet_name or "课表")
    grid = build_grid(snap, entries, mode, target_id, week)
    ncols = len(snap.days) + 1
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=ncols)
    ws.cell(row=1, column=1, value=title).font = TITLE_FONT
    ws.cell(row=1, column=1).alignment = CENTER
    ws.row_dimensions[1].height = 32
    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=ncols)
    ws.cell(row=2, column=1, value=subtitle).font = SUB_FONT
    ws.cell(row=2, column=1).alignment = CENTER

    heads = ["节次"] + [DAY_NAMES[d - 1] for d in snap.days]
    for j, h in enumerate(heads, 1):
        c = ws.cell(row=3, column=j, value=h)
        c.fill = HEADER_FILL
        c.font = HEADER_FONT
        c.alignment = CENTER
        c.border = BORDER
    ws.row_dimensions[3].height = 24

    for i, per in enumerate(range(1, snap.period_count + 1), 4):
        name = snap.period_names.get(per, f"第{per}节")
        st, et = snap.period_times.get(per, ("", ""))
        pc = ws.cell(row=i, column=1, value=f"{name}\n{st}-{et}".strip())
        pc.font = Font(name="微软雅黑", size=9, bold=True, color="374151")
        pc.alignment = CENTER
        pc.border = BORDER
        pc.fill = PatternFill("solid", fgColor="EDF2FA")
        ws.row_dimensions[i].height = 48
        for j, day in enumerate(snap.days, 2):
            cell_entries = grid.get((day, per), [])
            if cell_entries:
                e = cell_entries[0]
                lines = cell_lines(snap, e, mode, show_teacher, show_room, show_class)
                text = "\n".join(lines)
                if len(cell_entries) > 1:
                    text += f"\n(+{len(cell_entries) - 1})"
                color = snap.course_color(e["course_id"])
            else:
                text, color = "", "#FFFFFF"
            c = ws.cell(row=i, column=j, value=text)
            c.font = BODY_FONT
            c.alignment = CENTER
            c.border = BORDER
            c.fill = PatternFill("solid", fgColor=_tint(color, 0.86) if text else "FFFFFF")

    footer_row = 4 + snap.period_count + 1
    ws.merge_cells(start_row=footer_row, start_column=1, end_row=footer_row, end_column=ncols)
    ws.cell(row=footer_row, column=1,
            value=template.get("footer", "") + f"　生成时间：{datetime.now():%Y-%m-%d %H:%M}")
    ws.cell(row=footer_row, column=1).font = SUB_FONT
    ws.cell(row=footer_row, column=1).alignment = Alignment(horizontal="right")

    ws.column_dimensions["A"].width = 14
    for j in range(2, ncols + 1):
        ws.column_dimensions[get_column_letter(j)].width = 20
    ws.freeze_panes = "B4"


def export_timetable(path: str | Path, snap: DataSnapshot, entries: list[dict], mode: str,
                     target_id: int | None, week: int, template: dict,
                     subtitle: str, sheet_name: str) -> Path:
    wb = Workbook()
    ws = wb.active
    ws.title = "课表"
    _fill_sheet(ws, snap, entries, mode, target_id, week, template, subtitle, sheet_name)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(path))
    return Path(path)


def export_batch(path: str | Path, snap: DataSnapshot, entries: list[dict], week: int,
                 template: dict, subtitle: str, separate_dir: Path | None = None) -> list[Path]:
    """批量导出全校班级课表：一个文件多 Sheet，或拆成多个文件。"""
    out: list[Path] = []
    if separate_dir:
        separate_dir.mkdir(parents=True, exist_ok=True)
        for cid, cls in snap.classes.items():
            name = re.sub(r"[\\/:*?\"<>|]", "_", cls["name"])
            out.append(export_timetable(separate_dir / f"{name}课表.xlsx", snap, entries,
                                        "class", cid, week, template, subtitle, cls["name"]))
        return out
    wb = Workbook()
    wb.remove(wb.active)
    for cid, cls in snap.classes.items():
        ws = wb.create_sheet(title=re.sub(r"[\[\]\*\?/\\:]", "_", cls["name"])[:28])
        _fill_sheet(ws, snap, entries, "class", cid, week, template, subtitle, cls["name"])
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(path))
    return [Path(path)]


def export_stats_workbook(path: str | Path, sheets: list[tuple[str, list[str], list[list]]],
                          title: str = "统计报表") -> Path:
    wb = Workbook()
    wb.remove(wb.active)
    for name, headers, rows in sheets:
        ws = wb.create_sheet(title=re.sub(r"[\[\]\*\?/\\:]", "_", name)[:28])
        for j, h in enumerate(headers, 1):
            c = ws.cell(row=1, column=j, value=h)
            c.fill = HEADER_FILL
            c.font = HEADER_FONT
            c.alignment = CENTER
            c.border = BORDER
        for i, row in enumerate(rows, 2):
            for j, v in enumerate(row, 1):
                c = ws.cell(row=i, column=j, value=v)
                c.font = BODY_FONT
                c.alignment = CENTER
                c.border = BORDER
                if i % 2 == 0:
                    c.fill = PatternFill("solid", fgColor="F7F9FC")
        for j in range(1, len(headers) + 1):
            ws.column_dimensions[get_column_letter(j)].width = 16
        ws.freeze_panes = "A2"
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(path))
    return Path(path)


# ----------------------------------------------------------------------------
# 导入
# ----------------------------------------------------------------------------
IMPORT_SCHEMAS: dict[str, dict] = {
    "teacher": {
        "label": "教师",
        "columns": [("code", "工号"), ("name", "姓名"), ("subject", "学科"),
                    ("dept", "部门"), ("max_per_day", "日课时上限"), ("note", "备注")],
        "example": ["T101", "张三", "语文", "语文组", 6, ""],
    },
    "klass": {
        "label": "班级",
        "columns": [("name", "班级名称"), ("grade", "年级"), ("major", "专业"),
                    ("student_count", "人数"), ("head_teacher", "班主任工号"),
                    ("room", "教室名称"), ("note", "备注")],
        "example": ["高一(4)班", "高一", "", 45, "T001", "R101 教室", ""],
    },
    "student": {
        "label": "学生",
        "columns": [("sno", "学号"), ("name", "姓名"), ("gender", "性别"),
                    ("class", "班级"), ("teaching_class", "走班教学班"), ("note", "备注")],
        "example": ["20260101", "李四", "男", "高一(1)班", "书法选修A班", ""],
    },
    "course": {
        "label": "课程",
        "columns": [("name", "课程名称"), ("type", "课程类型"), ("default_weekly", "默认周课时"),
                    ("room_type", "指定教室类型"), ("color", "颜色"), ("note", "备注")],
        "example": ["美术", "选修", 1, "多媒体", "#5B8FF9", ""],
    },
    "room": {
        "label": "教室",
        "columns": [("name", "教室名称"), ("type", "教室类型"), ("capacity", "容量"),
                    ("building", "楼栋"), ("note", "备注")],
        "example": ["R301 教室", "普通", 50, "教学楼A", ""],
    },
    "plan": {
        "label": "教学计划",
        "columns": [("class", "班级"), ("course", "课程"), ("weekly_hours", "周课时"),
                    ("teachers", "教师工号(多个用、分隔)"), ("hours", "各教师课时(逗号分隔)"),
                    ("note", "备注")],
        "example": ["高一(1)班", "语文", 5, "T001、T002", "3,2", ""],
    },
    "grade": {
        "label": "年级",
        "columns": [("name", "年级名称"), ("note", "备注")],
        "example": ["高三", ""],
    },
    "period": {
        "label": "作息节次",
        "columns": [("name", "节次名称"), ("start", "开始时间"), ("end", "结束时间"),
                    ("is_break", "是否休息(是/否)")],
        "example": ["第九节", "17:40", "18:25", "否"],
    },
}


def export_import_template(kind: str, path: str | Path) -> Path:
    schema = IMPORT_SCHEMAS[kind]
    headers = [c[1] for c in schema["columns"]]
    return export_rows(path, f"{schema['label']}导入模板", headers, [schema["example"]],
                       title=f"{schema['label']}批量导入模板（请勿修改表头）")


def read_rows(path: str | Path, header_row: int = 1) -> tuple[list[str], list[list]]:
    wb = load_workbook(str(path), data_only=True)
    ws = wb.active
    headers = [str(c.value).strip() if c.value is not None else "" for c in ws[header_row]]
    rows = []
    for row in ws.iter_rows(min_row=header_row + 1, values_only=True):
        if all(v is None or str(v).strip() == "" for v in row):
            continue
        rows.append(["" if v is None else v for v in row])
    return headers, rows


def _norm(s: str) -> str:
    return str(s).replace(" ", "").replace("　", "").strip()


def import_into_db(db, kind: str, path: str | Path) -> tuple[int, int, list[str]]:
    """
    执行批量导入。返回 (新增数, 更新数, 错误列表)。
    按"名称/工号/学号"做 upsert，已存在则更新，避免重复数据。
    """
    schema = IMPORT_SCHEMAS[kind]
    headers, rows = read_rows(path)
    # 从界面下载的模板第 1 行是大标题、第 2 行才是表头；
    # 如果用户手工整理的表格直接从表头开始，则保持第 1 行为表头。
    expected = {_norm(c[1]) for c in schema["columns"]}
    if not expected.intersection({_norm(h) for h in headers}):
        headers, rows = read_rows(path, header_row=2)
    idx = {_norm(h): i for i, h in enumerate(headers)}
    errors: list[str] = []
    added = updated = 0

    def get(row, key: str) -> str:
        col = dict(schema["columns"])[key]
        i = idx.get(_norm(col))
        if i is None or i >= len(row):
            return ""
        return str(row[i]).strip()

    # 预取映射
    teachers = {t["code"]: t["id"] for t in db.q("SELECT id, code FROM teacher") if t["code"]}
    teachers_name = {t["name"]: t["id"] for t in db.q("SELECT id, name FROM teacher")}
    grades = {g["name"]: g["id"] for g in db.q("SELECT id, name FROM grade")}
    majors = {m["name"]: m["id"] for m in db.q("SELECT id, name FROM major")}
    classes = {c["name"]: c["id"] for c in db.q("SELECT id, name FROM klass")}
    courses = {c["name"]: c["id"] for c in db.q("SELECT id, name FROM course")}
    rooms = {r["name"]: r["id"] for r in db.q("SELECT id, name FROM room")}
    tc = {t["name"]: t["id"] for t in db.q("SELECT id, name FROM teaching_class")}

    for n, row in enumerate(rows, start=2):
        try:
            if kind == "teacher":
                code, name = get(row, "code"), get(row, "name")
                if not name:
                    errors.append(f"第{n}行：姓名不能为空")
                    continue
                data = {"code": code, "name": name, "subject": get(row, "subject"),
                        "dept": get(row, "dept"),
                        "max_per_day": int(get(row, "max_per_day") or 6),
                        "note": get(row, "note")}
                exist = None
                if code and code in teachers:
                    exist = teachers[code]
                elif name in teachers_name:
                    exist = teachers_name[name]
                if exist:
                    db.update("teacher", exist, data)
                    updated += 1
                else:
                    teachers[code or name] = db.insert("teacher", data)
                    added += 1

            elif kind == "grade":
                name = get(row, "name")
                if not name:
                    errors.append(f"第{n}行：年级名称不能为空")
                    continue
                if name in grades:
                    updated += 1
                else:
                    grades[name] = db.insert("grade", {"name": name, "note": get(row, "note")})
                    added += 1

            elif kind == "klass":
                name = get(row, "name")
                if not name:
                    errors.append(f"第{n}行：班级名称不能为空")
                    continue
                gname, mname = get(row, "grade"), get(row, "major")
                gid = grades.get(gname)
                if gname and gid is None:
                    gid = grades[gname] = db.insert("grade", {"name": gname, "note": ""})
                mid = majors.get(mname) if mname else None
                if mname and mid is None:
                    mid = majors[mname] = db.insert("major", {"grade_id": gid, "name": mname})
                head = get(row, "head_teacher")
                hid = teachers.get(head) or teachers_name.get(head)
                room = get(row, "room")
                data = {"name": name, "grade_id": gid, "major_id": mid,
                        "student_count": int(get(row, "student_count") or 45),
                        "head_teacher_id": hid, "room_id": rooms.get(room),
                        "note": get(row, "note")}
                if name in classes:
                    db.update("klass", classes[name], data)
                    updated += 1
                else:
                    classes[name] = db.insert("klass", data)
                    added += 1

            elif kind == "student":
                name = get(row, "name")
                cname = get(row, "class")
                if not name or not cname:
                    errors.append(f"第{n}行：姓名与班级不能为空")
                    continue
                if cname not in classes:
                    errors.append(f"第{n}行：班级「{cname}」不存在")
                    continue
                tcname = get(row, "teaching_class")
                data = {"sno": get(row, "sno"), "name": name, "gender": get(row, "gender"),
                        "class_id": classes[cname],
                        "teaching_class_id": tc.get(tcname) if tcname else None,
                        "note": get(row, "note")}
                sno = data["sno"]
                exist = db.q1("SELECT id FROM student WHERE sno=? AND sno<>''", (sno,)) if sno else None
                if exist:
                    db.update("student", exist["id"], data)
                    updated += 1
                else:
                    db.insert("student", data)
                    added += 1

            elif kind == "course":
                name = get(row, "name")
                if not name:
                    errors.append(f"第{n}行：课程名称不能为空")
                    continue
                ctype = get(row, "type") or "必修"
                if ctype not in COURSE_TYPES:
                    ctype = "必修"
                rtype = get(row, "room_type")
                if rtype and rtype not in ROOM_TYPES:
                    rtype = ""
                data = {"name": name, "type": ctype,
                        "default_weekly": int(get(row, "default_weekly") or 1),
                        "room_type": rtype, "color": get(row, "color") or "#5B8FF9",
                        "note": get(row, "note")}
                if name in courses:
                    db.update("course", courses[name], data)
                    updated += 1
                else:
                    courses[name] = db.insert("course", data)
                    added += 1

            elif kind == "room":
                name = get(row, "name")
                if not name:
                    errors.append(f"第{n}行：教室名称不能为空")
                    continue
                rtype = get(row, "type") or "普通"
                data = {"name": name, "type": rtype if rtype in ROOM_TYPES else "普通",
                        "capacity": int(get(row, "capacity") or 50),
                        "building": get(row, "building"), "note": get(row, "note")}
                if name in rooms:
                    db.update("room", rooms[name], data)
                    updated += 1
                else:
                    rooms[name] = db.insert("room", data)
                    added += 1

            elif kind == "plan":
                cname, coname = get(row, "class"), get(row, "course")
                if cname not in classes:
                    errors.append(f"第{n}行：班级「{cname}」不存在")
                    continue
                if coname not in courses:
                    errors.append(f"第{n}行：课程「{coname}」不存在")
                    continue
                term = db.current_term()
                weekly = int(get(row, "weekly_hours") or 1)
                exist = db.q1(
                    "SELECT id FROM teaching_plan WHERE term_id=? AND class_id=? AND course_id=?",
                    (term["id"], classes[cname], courses[coname]))
                if exist:
                    pid = exist["id"]
                    db.update("teaching_plan", pid, {"weekly_hours": weekly,
                                                     "note": get(row, "note")})
                    db.x("DELETE FROM plan_teacher WHERE plan_id=?", (pid,))
                    updated += 1
                else:
                    pid = db.insert("teaching_plan", {
                        "term_id": term["id"], "class_id": classes[cname],
                        "course_id": courses[coname], "weekly_hours": weekly,
                        "note": get(row, "note")})
                    added += 1
                tstr = get(row, "teachers").replace("，", "、").replace(",", "、")
                hstr = get(row, "hours").replace("，", ",")
                tlist = [x for x in re.split(r"[、;；/\s]+", tstr) if x]
                hlist = [int(float(x)) for x in re.split(r"[,]", hstr) if x.strip().isdigit()]
                if not tlist:
                    errors.append(f"第{n}行：未填写教师工号，已跳过教师分配")
                    continue
                for i, t in enumerate(tlist):
                    tid = teachers.get(t) or teachers_name.get(t)
                    if not tid:
                        errors.append(f"第{n}行：教师「{t}」不存在")
                        continue
                    hours = hlist[i] if i < len(hlist) else max(1, weekly // len(tlist))
                    if i == 0 and len(hlist) <= i:
                        hours = weekly - sum(hlist[:len(tlist) - 1]) if hlist else weekly
                    db.insert("plan_teacher", {"plan_id": pid, "teacher_id": tid,
                                               "hours": hours})

            elif kind == "period":
                name = get(row, "name")
                if not name:
                    errors.append(f"第{n}行：节次名称不能为空")
                    continue
                term = db.current_term()
                is_break = 1 if get(row, "is_break") in ("是", "1", "true", "True", "Y") else 0
                seq = db.scalar("SELECT COALESCE(MAX(seq),0)+1 FROM period WHERE term_id=?",
                                (term["id"],))
                teach = 0 if is_break else db.scalar(
                    "SELECT COALESCE(MAX(teach_index),0)+1 FROM period WHERE term_id=?",
                    (term["id"],))
                db.insert("period", {"term_id": term["id"], "seq": seq, "name": name,
                                     "start_time": get(row, "start"), "end_time": get(row, "end"),
                                     "is_break": is_break, "teach_index": teach})
                added += 1
        except Exception as exc:
            errors.append(f"第{n}行：{exc}")
    return added, updated, errors


def export_table(path: str | Path, title: str, headers: list[str], rows: list[list]) -> Path:
    return export_rows(path, title, headers, rows, title=title)
