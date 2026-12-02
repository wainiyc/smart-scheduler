"""学期与作息管理页。"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QSplitter, QVBoxLayout, QWidget)

from core import excel_io
from core.paths import export_dir
from ui import theme
from ui.pages.base import Page
from ui.widgets.common import (Card, FormDialog, Table, Toast, ask_save_path, button,
                               confirm, divider, muted)


class TermPage(Page):
    title = "学期与作息"
    subtitle = "设置学期起止、当前学期，以及每天节次与特殊时段"

    def build(self) -> None:
        split = QSplitter(Qt.Horizontal)
        split.setChildrenCollapsible(False)

        # ---------------- 学期 ----------------
        left = Card("学期管理", "当前学期决定排课范围")
        bar = QHBoxLayout()
        bar.setSpacing(8)
        bar.addStretch(1)
        bar.addWidget(button("删除", "danger", "trash", self._del_term))
        bar.addWidget(button("编辑", "secondary", "edit", self._edit_term))
        bar.addWidget(button("新增学期", "primary", "plus", self._add_term))
        left.add_layout(bar)

        self.term_table = Table([("name", "学期名称", 180), ("start_date", "开始", 100),
                                 ("end_date", "结束", 100), ("weeks", "周数", 60),
                                 ("cycle_text", "周次模式", 90), ("current_text", "当前", 60)])
        self.term_table.rowActivated.connect(lambda _: self._edit_term())
        self.term_table.itemSelectionChanged.connect(self._load_periods)
        left.add(self.term_table, 1)

        ops = QHBoxLayout()
        ops.setSpacing(8)
        ops.addWidget(button("设为当前学期", "secondary", "check", self._set_current))
        ops.addWidget(button("从上一学期复制作息", "secondary", "copy", self._copy_periods))
        left.add_layout(ops)
        left.add(muted("提示：切换当前学期后，排课、课表与统计都会随之切换到该学期数据。"))

        # ---------------- 作息 ----------------
        right = Card("作息节次", "支持大课间 / 午休等特殊时段")
        bar2 = QHBoxLayout()
        bar2.setSpacing(8)
        bar2.addWidget(button("上移", "ghost", None, lambda: self._move(-1)))
        bar2.addWidget(button("下移", "ghost", None, lambda: self._move(1)))
        bar2.addStretch(1)
        bar2.addWidget(button("导出", "secondary", "download", self._export_periods))
        bar2.addWidget(button("删除", "danger", "trash", self._del_period))
        bar2.addWidget(button("编辑", "secondary", "edit", self._edit_period))
        bar2.addWidget(button("新增节次", "primary", "plus", self._add_period))
        right.add_layout(bar2)

        self.period_table = Table([("seq", "序", 44), ("name", "名称", 130),
                                   ("start_time", "开始", 80), ("end_time", "结束", 80),
                                   ("kind_text", "类型", 90), ("teach_index", "教学节次", 80)])
        self.period_table.rowActivated.connect(lambda _: self._edit_period())
        right.add(self.period_table, 1)

        quick = QHBoxLayout()
        quick.setSpacing(8)
        quick.addWidget(button("生成标准作息（8 节 + 两休）", "secondary", "bolt",
                               self._generate_default))
        quick.addStretch(1)
        right.add_layout(quick)
        right.add(muted("大课间、午休等时段不参与排课；教学节次用于课表行号。"))

        split.addWidget(left)
        split.addWidget(right)
        split.setSizes([440, 660])
        self.root.addWidget(split, 1)

    # ------------------------------------------------------------------
    def refresh(self) -> None:
        terms = self.ctx.db.q("SELECT * FROM term ORDER BY id")
        for t in terms:
            cycle = int(t["week_cycle"] or 1)
            t["cycle_text"] = ("每周同表" if cycle == 1 else
                               ("单双周" if cycle == 2 else f"{cycle} 周循环"))
            t["current_text"] = "✔ 当前" if t["is_current"] else ""
        self.term_table.load(terms)
        if terms and self.term_table.currentRow() < 0:
            self.term_table.selectRow(0)
        self._load_periods()

    def _current_term_id(self) -> int | None:
        row = self.term_table.current_row()
        if row:
            return row["id"]
        term = self.ctx.term()
        return term["id"] if term else None

    def _load_periods(self) -> None:
        tid = self._current_term_id()
        if not tid:
            self.period_table.load([])
            return
        rows = self.ctx.db.q("SELECT * FROM period WHERE term_id=? ORDER BY seq", (tid,))
        for r in rows:
            r["kind_text"] = "休息" if r["is_break"] else "上课"
        self.period_table.load(rows)

    # ------------------------------------------------------------------
    def _term_fields(self):
        return [
            {"key": "name", "label": "学期名称", "required": True,
             "placeholder": "如：2026-2027学年 第一学期"},
            {"key": "start_date", "label": "开始日期", "type": "date"},
            {"key": "end_date", "label": "结束日期", "type": "date"},
            {"key": "weeks", "label": "总周数", "type": "int", "min": 1, "max": 60,
             "default": 20},
            {"key": "week_cycle", "label": "周次模式", "type": "combo",
             "options": [("每周同表", 1), ("2 周循环（单/双周）", 2),
                         ("3 周循环", 3), ("4 周循环", 4)]},
            {"key": "note", "label": "备注"},
        ]

    def _add_term(self) -> None:
        dlg = FormDialog(self, "新增学期", self._term_fields())
        if dlg.exec() and dlg.result_values:
            data = dlg.result_values
            count = self.ctx.db.scalar("SELECT COUNT(*) FROM term")
            data["is_current"] = 0 if count else 1
            tid = self.ctx.db.insert("term", data)
            self._generate_default(tid, silent=True)
            self.refresh()
            self.ctx.notify_data()
            Toast.show(self, "学期已创建，并生成标准作息", "success")

    def _edit_term(self) -> None:
        row = self.term_table.current_row()
        if not row:
            Toast.show(self, "请先选择学期", "error")
            return
        dlg = FormDialog(self, "编辑学期", self._term_fields(), values=row)
        if dlg.exec() and dlg.result_values:
            self.ctx.db.update("term", row["id"], dlg.result_values)
            self.refresh()
            self.ctx.notify_data()
            Toast.show(self, "已保存", "success")

    def _del_term(self) -> None:
        row = self.term_table.current_row()
        if not row:
            return
        n = self.ctx.db.scalar("SELECT COUNT(*) FROM schedule_version WHERE term_id=?", (row["id"],))
        if n:
            Toast.show(self, f"该学期下还有 {n} 个课表版本，请先删除版本", "error")
            return
        if confirm(self, "删除学期", f"确定删除「{row['name']}」及其作息、教学计划吗？", danger=True):
            self.ctx.db.x("DELETE FROM period WHERE term_id=?", (row["id"],))
            self.ctx.db.x("DELETE FROM teaching_plan WHERE term_id=?", (row["id"],))
            self.ctx.db.delete("term", row["id"])
            self.refresh()
            self.ctx.notify_data()
            Toast.show(self, "已删除", "success")

    def _set_current(self) -> None:
        row = self.term_table.current_row()
        if not row:
            return
        self.ctx.db.x("UPDATE term SET is_current=0")
        self.ctx.db.x("UPDATE term SET is_current=1 WHERE id=?", (row["id"],))
        self.refresh()
        self.ctx.notify_data()
        if self.mw:
            self.mw.reload_context()
        Toast.show(self, f"当前学期已切换为「{row['name']}」", "success")

    # ------------------------------------------------------------------
    def _period_fields(self, row: dict | None = None):
        return [
            {"key": "name", "label": "节次名称", "required": True, "placeholder": "第一节 / 大课间"},
            {"key": "start_time", "label": "开始时间", "type": "time"},
            {"key": "end_time", "label": "结束时间", "type": "time"},
            {"key": "is_break", "label": "时段类型", "type": "combo",
             "options": [("上课节次", 0), ("休息/特殊时段", 1)]},
        ]

    def _add_period(self) -> None:
        tid = self._current_term_id()
        if not tid:
            Toast.show(self, "请先创建学期", "error")
            return
        dlg = FormDialog(self, "新增节次", self._period_fields())
        if dlg.exec() and dlg.result_values:
            v = dlg.result_values
            seq = self.ctx.db.scalar(
                "SELECT COALESCE(MAX(seq),0)+1 FROM period WHERE term_id=?", (tid,))
            teach = 0 if v["is_break"] else self.ctx.db.scalar(
                "SELECT COALESCE(MAX(teach_index),0)+1 FROM period WHERE term_id=?", (tid,))
            self.ctx.db.insert("period", {**v, "term_id": tid, "seq": seq, "teach_index": teach})
            self._load_periods()
            self.ctx.notify_data()
            Toast.show(self, "已新增节次", "success")

    def _edit_period(self) -> None:
        row = self.period_table.current_row()
        if not row:
            Toast.show(self, "请先选择节次", "error")
            return
        dlg = FormDialog(self, "编辑节次", self._period_fields(), values=row)
        if dlg.exec() and dlg.result_values:
            v = dlg.result_values
            old_break = row["is_break"]
            if old_break != v["is_break"]:
                if v["is_break"]:
                    v["teach_index"] = 0
                else:
                    tid = row["term_id"]
                    v["teach_index"] = self.ctx.db.scalar(
                        "SELECT COALESCE(MAX(teach_index),0)+1 FROM period WHERE term_id=?",
                        (tid,))
            self.ctx.db.update("period", row["id"], v)
            self._load_periods()
            self.ctx.notify_data()
            Toast.show(self, "已保存", "success")

    def _del_period(self) -> None:
        row = self.period_table.current_row()
        if not row:
            return
        if confirm(self, "删除节次", f"确定删除「{row['name']}」吗？", danger=True):
            self.ctx.db.delete("period", row["id"])
            self._load_periods()
            self.ctx.notify_data()

    def _move(self, delta: int) -> None:
        row = self.period_table.current_row()
        if not row:
            return
        rows = self.ctx.db.q("SELECT * FROM period WHERE term_id=? ORDER BY seq", (row["term_id"],))
        idx = next((i for i, r in enumerate(rows) if r["id"] == row["id"]), -1)
        j = idx + delta
        if idx < 0 or j < 0 or j >= len(rows):
            return
        a, b = rows[idx], rows[j]
        self.ctx.db.x("UPDATE period SET seq=? WHERE id=?", (b["seq"], a["id"]))
        self.ctx.db.x("UPDATE period SET seq=? WHERE id=?", (a["seq"], b["id"]))
        self._load_periods()
        self.period_table.selectRow(j)

    def _generate_default(self, term_id: int | None = None, silent: bool = False) -> None:
        tid = term_id or self._current_term_id()
        if not tid:
            Toast.show(self, "请先创建学期", "error")
            return
        if not silent and not confirm(self, "生成标准作息",
                                      "将清空当前学期的作息表并生成「8 节课 + 大课间 + 午休」，继续？"):
            return
        self.ctx.db.x("DELETE FROM period WHERE term_id=?", (tid,))
        layout = [
            ("第一节", "08:00", "08:45", 0), ("大课间", "08:45", "09:15", 1),
            ("第二节", "09:15", "10:00", 0), ("第三节", "10:10", "10:55", 0),
            ("第四节", "11:05", "11:50", 0), ("午休", "11:50", "14:00", 1),
            ("第五节", "14:00", "14:45", 0), ("第六节", "14:55", "15:40", 0),
            ("第七节", "15:50", "16:35", 0), ("第八节", "16:45", "17:30", 0),
        ]
        teach = 1
        for seq, (name, st, et, is_break) in enumerate(layout, start=1):
            self.ctx.db.insert("period", {
                "term_id": tid, "seq": seq, "name": name, "start_time": st, "end_time": et,
                "is_break": is_break, "teach_index": 0 if is_break else teach,
            })
            if not is_break:
                teach += 1
        self.refresh()
        self.ctx.notify_data()
        if not silent:
            Toast.show(self, "标准作息已生成", "success")

    def _copy_periods(self) -> None:
        terms = [t for t in self.ctx.db.q("SELECT * FROM term ORDER BY id DESC")
                 if t["id"] != self._current_term_id()]
        if not terms:
            Toast.show(self, "没有其他学期可复制", "error")
            return
        dlg = FormDialog(self, "从其他学期复制作息", [
            {"key": "src", "label": "源学期", "type": "combo",
             "options": [(t["name"], t["id"]) for t in terms]},
            {"key": "replace", "label": "覆盖现有作息", "type": "combo",
             "options": [("是，清空当前作息", 1), ("否，追加到末尾", 0)]},
        ])
        if not (dlg.exec() and dlg.result_values):
            return
        src, replace = dlg.result_values["src"], dlg.result_values["replace"]
        tid = self._current_term_id()
        if replace:
            self.ctx.db.x("DELETE FROM period WHERE term_id=?", (tid,))
        base_seq = 0 if replace else self.ctx.db.scalar(
            "SELECT COALESCE(MAX(seq),0) FROM period WHERE term_id=?", (tid,))
        teach = 0 if replace else self.ctx.db.scalar(
            "SELECT COALESCE(MAX(teach_index),0) FROM period WHERE term_id=?", (tid,))
        rows = self.ctx.db.q("SELECT * FROM period WHERE term_id=? ORDER BY seq", (src,))
        for r in rows:
            base_seq += 1
            if not r["is_break"]:
                teach += 1
            self.ctx.db.insert("period", {
                "term_id": tid, "seq": base_seq, "name": r["name"],
                "start_time": r["start_time"], "end_time": r["end_time"],
                "is_break": r["is_break"],
                "teach_index": 0 if r["is_break"] else teach,
            })
        self._load_periods()
        self.ctx.notify_data()
        Toast.show(self, f"已复制 {len(rows)} 条作息", "success")

    def _export_periods(self) -> None:
        path = ask_save_path(self, str(export_dir() / "作息表.xlsx"))
        if not path:
            return
        headers, rows = self.period_table.export_data()
        excel_io.export_rows(path, "作息表", headers, rows, title="作息时间表")
        Toast.show(self, "已导出", "success")
