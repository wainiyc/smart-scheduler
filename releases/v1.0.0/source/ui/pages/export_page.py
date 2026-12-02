"""导出中心：班级/教师/教室课表导出为 Excel 或 PDF，支持批量与自定义模板。"""
from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QGridLayout, QHBoxLayout, QLabel,
                               QLineEdit, QSplitter, QVBoxLayout, QWidget)

from core import excel_io
from core import pdf_export
from core.domain import DAY_NAMES
from core.grid import build_grid, cell_lines, week_options
from core.paths import export_dir
from ui.pages.base import Page
from ui.widgets.common import (BusyDialog, Card, Table, Toast, ask_dir, ask_save_path, button,
                               divider, muted, open_dir_containing)


class ExportPage(Page):
    title = "导出中心"
    subtitle = "课表导出为 Excel / PDF，支持批量导出全校班级与自定义模板"

    def build(self) -> None:
        split = QSplitter(Qt.Horizontal)
        split.setChildrenCollapsible(False)

        # ---------------- 左：导出选项 ----------------
        card = Card("导出设置", "")
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(12)
        grid.setColumnStretch(1, 1)

        self.scope_combo = QComboBox()
        self.scope_combo.addItem("单个班级课表", "class")
        self.scope_combo.addItem("单个教师课表", "teacher")
        self.scope_combo.addItem("单个教室课表", "room")
        self.scope_combo.addItem("全校班级课表（批量）", "batch")
        self.scope_combo.currentIndexChanged.connect(self._fill_targets)
        self.target_combo = QComboBox()
        self.target_combo.currentIndexChanged.connect(lambda _: self._preview())
        self.week_combo = QComboBox()
        self.week_combo.currentIndexChanged.connect(lambda _: self._preview())
        self.format_combo = QComboBox()
        self.format_combo.addItem("Excel（.xlsx）", "excel")
        self.format_combo.addItem("PDF（.pdf）", "pdf")
        self.batch_mode = QComboBox()
        self.batch_mode.addItem("一个文件，多个 Sheet", "sheets")
        self.batch_mode.addItem("按班级拆分为多个文件", "files")

        rows = [("导出范围", self.scope_combo), ("导出对象", self.target_combo),
                ("周次", self.week_combo), ("文件格式", self.format_combo),
                ("批量方式", self.batch_mode)]
        for i, (label, w) in enumerate(rows):
            lb = QLabel(label)
            lb.setObjectName("Muted")
            grid.addWidget(lb, i, 0)
            grid.addWidget(w, i, 1)
        card.add_layout(grid)
        card.addWidget(divider())

        # 显示字段
        card.add(QLabel("显示字段"))
        cb_row = QHBoxLayout()
        self.cb_teacher = QCheckBox("教师姓名")
        self.cb_room = QCheckBox("教室名称")
        self.cb_class = QCheckBox("班级名称")
        self.cb_teacher.setChecked(True)
        self.cb_room.setChecked(True)
        for cb in (self.cb_teacher, self.cb_room, self.cb_class):
            cb.stateChanged.connect(self._preview)
            cb_row.addWidget(cb)
        cb_row.addStretch(1)
        card.add_layout(cb_row)

        card.add(divider())
        card.add(QLabel("自定义导出模板"))
        self.title_edit = QLineEdit()
        self.title_edit.setPlaceholderText("{name}课表")
        self.sub_edit = QLineEdit()
        self.sub_edit.setPlaceholderText("{term}　{week_text}")
        self.footer_edit = QLineEdit()
        self.footer_edit.setPlaceholderText("页脚说明")
        tg = QGridLayout()
        tg.setHorizontalSpacing(12)
        tg.setVerticalSpacing(10)
        tg.setColumnStretch(1, 1)
        for i, (label, w) in enumerate((("标题", self.title_edit), ("副标题", self.sub_edit),
                                        ("页脚", self.footer_edit))):
            lb = QLabel(label)
            lb.setObjectName("Muted")
            tg.addWidget(lb, i, 0)
            tg.addWidget(w, i, 1)
        card.add_layout(tg)
        card.add(muted("可用占位符：{name} 对象名称、{term} 学期、{week_text} 周次"))

        out_row = QHBoxLayout()
        out_row.setSpacing(8)
        self.out_edit = QLineEdit(str(export_dir()))
        out_row.addWidget(self.out_edit, 1)
        out_row.addWidget(button("浏览", "secondary", "file", self._choose_dir))
        card.add_layout(out_row)

        act = QHBoxLayout()
        act.setSpacing(8)
        act.addWidget(button("保存为模板", "secondary", "check", self._save_template))
        act.addStretch(1)
        act.addWidget(button("开始导出", "primary", "download", self._do_export))
        card.add_layout(act)
        split.addWidget(card)

        # ---------------- 右：预览 ----------------
        prev = Card("导出预览", "预览内容与实际导出文件一致")
        self.preview_title = QLabel("—")
        self.preview_title.setObjectName("H2")
        prev.add(self.preview_title)
        self.preview_table = Table([("period", "节次", 130)] +
                                   [(f"d{d}", DAY_NAMES[d - 1], 120) for d in range(1, 6)])
        prev.add(self.preview_table, 1)
        self.preview_hint = muted("")
        prev.add(self.preview_hint)
        split.addWidget(prev)
        split.setSizes([420, 700])
        self.root.addWidget(split, 1)

        self._load_template()
        self._fill_targets()

    # ------------------------------------------------------------------
    def _load_template(self) -> None:
        tpl = self.ctx.db.get_json_setting("export_template", {}) or {}
        self.title_edit.setText(tpl.get("title", "{name}课表"))
        self.sub_edit.setText(tpl.get("subtitle", "{term}　{week_text}"))
        self.footer_edit.setText(tpl.get("footer", ""))
        self.cb_teacher.setChecked(bool(tpl.get("show_teacher", True)))
        self.cb_room.setChecked(bool(tpl.get("show_room", True)))
        self.cb_class.setChecked(bool(tpl.get("show_class", False)))

    def _save_template(self) -> None:
        tpl = self._template()
        self.ctx.db.set_setting("export_template", json.dumps(tpl, ensure_ascii=False))
        self.ctx.db.set_setting("show_teacher", "1" if tpl["show_teacher"] else "0")
        self.ctx.db.set_setting("show_room", "1" if tpl["show_room"] else "0")
        self.ctx.db.set_setting("show_class", "1" if tpl["show_class"] else "0")
        Toast.show(self, "导出模板已保存", "success")

    def _template(self) -> dict:
        return {
            "title": self.title_edit.text() or "{name}课表",
            "subtitle": self.sub_edit.text() or "{term}　{week_text}",
            "footer": self.footer_edit.text(),
            "show_teacher": self.cb_teacher.isChecked(),
            "show_room": self.cb_room.isChecked(),
            "show_class": self.cb_class.isChecked(),
        }

    def _fill_targets(self) -> None:
        snap = self.ctx.snapshot()
        scope = self.scope_combo.currentData()
        self.target_combo.blockSignals(True)
        self.target_combo.clear()
        if scope == "class":
            for c in snap.classes.values():
                self.target_combo.addItem(c["name"], c["id"])
        elif scope == "teacher":
            for t in snap.teachers.values():
                self.target_combo.addItem(t["name"], t["id"])
        elif scope == "room":
            for r in snap.rooms.values():
                self.target_combo.addItem(r["name"], r["id"])
        else:
            self.target_combo.addItem("全部班级", None)
        self.target_combo.blockSignals(False)
        batch = scope == "batch"
        self.target_combo.setEnabled(not batch)
        self.batch_mode.setEnabled(batch)
        self.format_combo.setEnabled(not batch or True)
        self._fill_weeks()
        self._preview()

    def _fill_weeks(self) -> None:
        self.week_combo.blockSignals(True)
        self.week_combo.clear()
        for label, value in week_options(self.ctx.term()):
            self.week_combo.addItem(label, value)
        self.week_combo.blockSignals(False)

    def refresh(self) -> None:
        self._fill_targets()

    # ------------------------------------------------------------------
    def _preview(self) -> None:
        snap = self.ctx.snapshot()
        entries = self.ctx.service.entries(self.ctx.current_version_id) \
            if self.ctx.current_version_id else []
        scope = self.scope_combo.currentData()
        mode = "class" if scope == "batch" else scope
        target = self.target_combo.currentData() if scope != "batch" else None
        week = self.week_combo.currentData() or 0
        tpl = self._template()
        grid = build_grid(snap, entries, mode, target, week)

        cols = [("period", "节次", 152)] + [(f"d{d}", DAY_NAMES[d - 1], 120) for d in snap.days]
        self.preview_table.set_columns(cols)
        rows = []
        for per in range(1, snap.period_count + 1):
            st, et = snap.period_times.get(per, ("", ""))
            row = {"period": f'{snap.period_names.get(per, f"第{per}节")} {st}-{et}'}
            for day in snap.days:
                lst = grid.get((day, per), [])
                row[f"d{day}"] = "\n".join(cell_lines(snap, lst[0], mode,
                                                     tpl["show_teacher"], tpl["show_room"],
                                                     tpl["show_class"])) if lst else ""
            rows.append(row)
        self.preview_table.setWordWrap(True)
        self.preview_table.load(rows)
        self.preview_table.resizeRowsToContents()
        for r in range(self.preview_table.rowCount()):
            if self.preview_table.rowHeight(r) < 48:
                self.preview_table.setRowHeight(r, 48)
        name = "全校班级" if scope == "batch" else (self.target_combo.currentText() or "—")
        self.preview_title.setText(
            tpl["title"].format(name=name) + "　" + tpl["subtitle"].format(
                term=snap.term["name"], week_text=self.week_combo.currentText()))
        self.preview_hint.setText(f"共 {snap.period_count} 个节次 × {len(snap.days)} 天；"
                                  f"当前版本 #{self.ctx.current_version_id or '-'}")

    def _choose_dir(self) -> None:
        d = ask_dir(self, "选择导出目录")
        if d:
            self.out_edit.setText(d)

    # ------------------------------------------------------------------
    def _do_export(self) -> None:
        if not self.ctx.current_version_id:
            Toast.show(self, "当前没有课表版本", "error")
            return
        snap = self.ctx.snapshot()
        entries = self.ctx.service.entries(self.ctx.current_version_id, refresh=True)
        scope = self.scope_combo.currentData()
        fmt = self.format_combo.currentData()
        week = self.week_combo.currentData() or 0
        tpl = self._template()
        out_dir = Path(self.out_edit.text() or str(export_dir()))
        out_dir.mkdir(parents=True, exist_ok=True)
        week_text = self.week_combo.currentText()
        term_name = snap.term["name"]

        busy = BusyDialog(self, "正在导出…")
        busy.show()
        try:
            if scope == "batch":
                subtitle = tpl["subtitle"].format(term=term_name, week_text=week_text)
                if fmt == "excel" and self.batch_mode.currentData() == "sheets":
                    path = out_dir / f"全校班级课表_{term_name}.xlsx"
                    files = excel_io.export_batch(path, snap, entries, week, tpl, subtitle)
                elif fmt == "excel":
                    files = excel_io.export_batch(out_dir / "_batch", snap, entries, week, tpl,
                                                  subtitle, separate_dir=out_dir / "班级课表")
                else:
                    files = []
                    for cid, cls in snap.classes.items():
                        p = out_dir / f"{cls['name']}_课表.pdf"
                        files.append(pdf_export.export_timetable_pdf(
                            p, snap, entries, "class", cid, week, tpl,
                            tpl["title"].format(name=cls["name"]),
                            tpl["subtitle"].format(term=term_name, week_text=week_text)))
            else:
                mode = scope
                target = self.target_combo.currentData()
                name = self.target_combo.currentText()
                if fmt == "excel":
                    path = out_dir / f"{name}_课表.xlsx"
                    files = [excel_io.export_timetable(
                        path, snap, entries, mode, target, week, tpl,
                        tpl["subtitle"].format(term=term_name, week_text=week_text), name)]
                else:
                    path = out_dir / f"{name}_课表.pdf"
                    files = [pdf_export.export_timetable_pdf(
                        path, snap, entries, mode, target, week, tpl,
                        tpl["title"].format(name=name),
                        tpl["subtitle"].format(term=term_name, week_text=week_text))]
        except Exception as exc:
            busy.close()
            Toast.show(self, f"导出失败：{exc}", "error")
            return
        busy.close()
        if not files:
            Toast.show(self, "没有可导出的内容", "error")
            return
        self.ctx.db.log(self.ctx.current_version_id, "导出课表",
                        new_pos=f"{len(files)} 个文件", reason=str(files[0].parent))
        Toast.show(self, f"已导出 {len(files)} 个文件到 {files[0].parent}", "success")
        open_dir_containing(files[0])
