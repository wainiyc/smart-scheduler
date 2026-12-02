"""交付前集成自检脚本（不随 exe 发布，仅用于验收）。"""
from __future__ import annotations

import json
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from core.db import DB, seed_if_empty  # noqa: E402
from core.domain import DataSnapshot  # noqa: E402
from core.engine import EngineOptions, ScheduleEngine  # noqa: E402
from core.excel_io import (export_batch, export_import_template, export_stats_workbook,  # noqa: E402
                           export_timetable, import_into_db)
from core.grid import build_grid  # noqa: E402
from core.h5 import H5Server, build_html  # noqa: E402
from core.pdf_export import export_timetable_pdf  # noqa: E402
from core.service import ScheduleService  # noqa: E402
from core.validator import HARD, Validator  # noqa: E402

OUT = ROOT / "build" / "_selfcheck"
OUT.mkdir(parents=True, exist_ok=True)
results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, bool(ok), detail))
    print(("  OK  " if ok else " FAIL ") + name + (" | " + detail if detail else ""), flush=True)


print("=== SmartScheduler 集成自检 ===", flush=True)
tmp = Path(tempfile.mkdtemp(prefix="ss_check_"))
db = DB(tmp / "scheduler.db")

# 1. 建库 + 示例数据
t0 = time.time()
created = seed_if_empty(db)
snap = DataSnapshot(db)
check("首次建库与示例数据", created and len(snap.classes) == 6 and len(snap.teachers) == 12
      and len(snap.rooms) == 10 and len(snap.plans) > 0,
      f"建库 {time.time() - t0:.1f}s；{len(snap.classes)} 班/{len(snap.teachers)} 教师/"
      f"{len(snap.rooms)} 教室/{len(snap.plans)} 教学计划")
rules = {t: db.scalar(f"SELECT COUNT(*) FROM {t}") for t in
         ("rule_unavail", "preassign", "rule_double", "rule_mutex_teacher",
          "rule_mutex_course", "rule_pref", "room_course_compat")}
check("禁排/预排/连堂/互斥/偏好规则齐备", all(v > 0 for v in rules.values()), str(rules))

svc = ScheduleService(db)
old_vid = db.scalar("SELECT MAX(id) FROM schedule_version")
entries0 = svc.entries(old_vid)
check("首次启动自动生成示例课表", len(entries0) > 100, f"{len(entries0)} 节")

# 2. 自动排课（多次运行生成独立版本）
t0 = time.time()
engine = ScheduleEngine(snap, EngineOptions(time_limit=45, optimize_rounds=1200))
result = engine.run(progress=lambda *a: None)
elapsed = time.time() - t0
check("自动排课运行完成", not result.cancelled and result.total_units > 0,
      f"{elapsed:.1f}s；排入 {result.placed_hours}/{result.total_hours} 课时")
check("排课结果含报告/未排清单/建议/日志",
      all(hasattr(result, k) for k in ("unplaced", "suggestions", "log", "conflicts"))
      and bool(result.log),
      f"建议 {len(result.suggestions)} 条，日志 {len(result.log)} 条")
vid = svc.create_version("自检排课版本", note="集成自检")
svc.save_result(vid, result)
svc.update_report(vid, result.conflicts)
entries = svc.entries(vid)
conflicts = Validator(snap).validate(entries)
hard = [c for c in conflicts if c["level"] == HARD]
check("排课结果无硬冲突", not hard, f"硬冲突 {len(hard)}；软约束 {len(conflicts) - len(hard)}")
check("多次运行生成独立版本", db.scalar("SELECT COUNT(*) FROM schedule_version") >= 2,
      f"版本数 {db.scalar('SELECT COUNT(*) FROM schedule_version')}")

# 3. 手动调整 / 强排 / 日志 / 撤销
a = entries[0]
b = next((e for e in entries if e["class_id"] == a["class_id"] and e["id"] != a["id"]), None)
if b:
    det = svc.check_move(vid, a, b["day"], b["period"], b["room_id"])
    check("冲突检测可拦截非法拖动", len(det) > 0, f"检测到 {len(det)} 项冲突")
    before_logs = len(svc.logs(vid))
    conflict = svc.move_entry(vid, a["id"], b["day"], b["period"], strong=True,
                              reason="自检强排")
    warns = svc.warnings(vid)
    check("强排允许放置并记录警告日志", len(conflict) > 0 and len(warns) > 0
          and len(svc.logs(vid)) > before_logs,
          f"警告 {len(warns)} 条，调课日志 {len(svc.logs(vid))} 条")
    check("调课可撤销", svc.undo() and svc.entries(vid, True)[0]["day"] == entries[0]["day"],
          "撤销后恢复原课表")
unlocked = next(e for e in entries if not e.get("locked"))
locked = svc.toggle_lock(vid, unlocked["id"])
unlocked_again = svc.toggle_lock(vid, unlocked["id"])
check("课程锁定/解锁", locked is True and unlocked_again is False,
      f"id={unlocked['id']} first={locked} second={unlocked_again}")
n_clear = svc.clear_scope(vid, "class", entries[0]["class_id"])
check("一键清空班级课表", n_clear > 0 and svc.undo(), f"清空 {n_clear} 节并撤销")

# 4. 版本发布 / 回滚 / 对比
svc.publish(vid)
check("课表发布标记", db.q1("SELECT status FROM schedule_version WHERE id=?", (vid,))["status"]
      == "published", f"version #{vid}")
new_vid = svc.rollback(vid)
cmp = svc.compare(vid, new_vid)
check("版本回滚与对比",
      db.scalar("SELECT COUNT(*) FROM schedule_entry WHERE version_id=?", (new_vid,)) > 0
      and "same" in cmp, f"回滚到 #{new_vid}，相同 {cmp['same']} 项")

# 5. Excel 导入导出
tpl = OUT / "教师导入模板.xlsx"
export_import_template("teacher", tpl)
add, upd, err = import_into_db(db, "teacher", tpl)
check("Excel 模板下载与批量导入", tpl.exists() and add + upd >= 1 and not err,
      f"新增 {add}/更新 {upd}/错误 {len(err)}")
xlsx = OUT / "班级课表.xlsx"
export_timetable(xlsx, snap, entries, "class", entries[0]["class_id"], 0,
                 {"show_teacher": True, "show_room": True}, "自检", "高一(1)班")
check("班级课表 Excel 导出", xlsx.stat().st_size > 5000, f"{xlsx.stat().st_size} 字节")
batch = OUT / "全校班级课表.xlsx"
export_batch(batch, snap, entries, 0, {}, "自检")
from openpyxl import load_workbook  # noqa: E402
check("批量导出（多 Sheet）", len(load_workbook(batch).sheetnames) == len(snap.classes),
      f"{len(load_workbook(batch).sheetnames)} 个 Sheet")
stats_xlsx = OUT / "统计报表.xlsx"
export_stats_workbook(stats_xlsx, [("教师课时", ["姓名", "周课时"], [["张三", 12]])])
check("统计报表 Excel 导出", stats_xlsx.stat().st_size > 3000, "")
pdf = OUT / "班级课表.pdf"
export_timetable_pdf(pdf, snap, entries, "class", entries[0]["class_id"], 0, {}, "自检课表", "自检")
head = pdf.read_bytes()[:5]
check("课表 PDF 导出", head == b"%PDF-" and pdf.stat().st_size > 3000,
      f"{pdf.stat().st_size} 字节")

# 6. 统计报表数据
check("教师/班级/教室/概览统计",
      len(svc.teacher_stats(vid)) == len(snap.teachers)
      and len(svc.class_stats(vid)) == len(snap.plans)
      and len(svc.room_stats(vid)) == len(snap.rooms)
      and svc.overview(vid)["scheduled"] > 0, "")

# 7. 多周循环（3 周）过滤
probe = {**entries[0], "week_parity": 2}
pos = (probe["day"], probe["period"])
cid = probe["class_id"]
g0 = build_grid(snap, [probe], "class", cid, 0)
g2 = build_grid(snap, [probe], "class", cid, 2)
g3 = build_grid(snap, [probe], "class", cid, 3)
check("多周循环周次过滤", pos in g0 and pos in g2 and pos not in g3,
      "循环第2周课程仅在全部/第2周视图出现")

# 8. H5 移动端预览
html = build_html(snap, entries, 0)
srv = H5Server()
url = srv.start(html)
with urllib.request.urlopen(url, timeout=5) as resp:
    body = resp.read().decode("utf-8")
check("本地 H5 课表服务", resp.status == 200 and "智能课表" in body and "DATA" in body,
      f"{len(body)} 字节；{url}")
srv.stop()

# 8. 数据持久化
db.close()
db2 = DB(tmp / "scheduler.db")
check("SQLite 持久化（关闭重开）",
      db2.scalar("SELECT COUNT(*) FROM schedule_entry") > 0
      and db2.scalar("SELECT COUNT(*) FROM adjust_log") > 0,
      f"{db2.scalar('SELECT COUNT(*) FROM schedule_entry')} 条排课保留")
db2.close()

# 汇总
print("\n=== 自检汇总 ===", flush=True)
for name, ok, detail in results:
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  ({detail})" if detail else ""), flush=True)
(OUT / "selfcheck.json").write_text(
    json.dumps([{"name": n, "ok": o, "detail": d} for n, o, d in results],
               ensure_ascii=False, indent=2), encoding="utf-8")
failed = [n for n, o, _ in results if not o]
print(f"\n合计 {len(results)} 项，通过 {len(results) - len(failed)} 项，失败 {len(failed)} 项",
      flush=True)
sys.exit(1 if failed else 0)
