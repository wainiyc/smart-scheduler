"""课表发布与版本管理：发布、历史版本、回滚、对比。"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QDialog, QHBoxLayout, QLabel, QSplitter,
                               QVBoxLayout, QWidget)

from ui import theme
from ui.pages.base import Page
from ui.widgets.common import Card, FormDialog, Table, Toast, button, confirm, divider, muted


class CompareDialog(QDialog):
    def __init__(self, parent, ctx, v1: int, v2: int):
        super().__init__(parent)
        self.setWindowTitle("版本对比")
        self.resize(1080, 640)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 14)
        lay.setSpacing(12)
        head = QLabel("课表版本对比")
        head.setObjectName("H1")
        lay.addWidget(head)

        row = QHBoxLayout()
        row.setSpacing(10)
        self.c1 = QComboBox()
        self.c2 = QComboBox()
        for v in ctx.db.versions():
            label = f"#{v['id']} {v['name']}（{v['created_at'] or ''}）"
            self.c1.addItem(label, v["id"])
            self.c2.addItem(label, v["id"])
        idx1 = self.c1.findData(v1)
        idx2 = self.c2.findData(v2)
        if idx1 >= 0:
            self.c1.setCurrentIndex(idx1)
        if idx2 >= 0:
            self.c2.setCurrentIndex(idx2)
        row.addWidget(QLabel("版本 A"))
        row.addWidget(self.c1, 1)
        row.addWidget(QLabel("版本 B"))
        row.addWidget(self.c2, 1)
        row.addWidget(button("对比", "primary", "swap", self._run))
        lay.addLayout(row)

        self.summary = muted("")
        lay.addWidget(self.summary)

        split = QSplitter(Qt.Horizontal)
        left_box = QWidget()
        lv = QVBoxLayout(left_box)
        lv.setContentsMargins(0, 0, 0, 0)
        self.lb_a = QLabel("仅在 A 中")
        self.lb_a.setObjectName("H2")
        lv.addWidget(self.lb_a)
        self.table_a = Table([("class_name", "班级", 100), ("course_name", "课程", 90),
                              ("teacher_name", "教师", 80), ("pos", "位置", 100)])
        lv.addWidget(self.table_a, 1)
        right_box = QWidget()
        rv = QVBoxLayout(right_box)
        rv.setContentsMargins(0, 0, 0, 0)
        self.lb_b = QLabel("仅在 B 中")
        self.lb_b.setObjectName("H2")
        rv.addWidget(self.lb_b)
        self.table_b = Table([("class_name", "班级", 100), ("course_name", "课程", 90),
                              ("teacher_name", "教师", 80), ("pos", "位置", 100)])
        rv.addWidget(self.table_b, 1)
        split.addWidget(left_box)
        split.addWidget(right_box)
        lay.addWidget(split, 1)

        bar = QHBoxLayout()
        bar.addStretch(1)
        bar.addWidget(button("关闭", "secondary", None, self.accept))
        lay.addLayout(bar)
        self._run()

    def _run(self) -> None:
        ctx = self.parent().ctx if hasattr(self.parent(), "ctx") else None
        ctx = ctx or self._ctx
        a, b = self.c1.currentData(), self.c2.currentData()
        if not a or not b or a == b:
            self.summary.setText("请选择两个不同的版本")
            return
        diff = ctx.service.compare(a, b)
        self.lb_a.setText(f"仅在 A（#{a}）中有：{diff['only_a']} 条")
        self.lb_b.setText(f"仅在 B（#{b}）中有：{diff['only_b']} 条")
        self.summary.setText(
            f"两版相同 {diff['same']} 条　A 独有 {diff['only_a']} 条　B 独有 {diff['only_b']} 条")
        self.table_a.load(diff["only_a_rows"])
        self.table_b.load(diff["only_b_rows"])


class VersionPage(Page):
    title = "发布与版本"
    subtitle = "发布锁定、历史版本保留、回滚与版本对比"

    def build(self) -> None:
        card = Card("课表版本", "每次自动排课或手动生成都会产生新的独立版本")
        bar = QHBoxLayout()
        bar.setSpacing(8)
        bar.addStretch(1)
        bar.addWidget(button("版本对比", "secondary", "swap", self._compare))
        bar.addWidget(button("回滚到此版本", "secondary", "undo", self._rollback))
        bar.addWidget(button("重命名", "secondary", "edit", self._rename))
        bar.addWidget(button("删除", "danger", "trash", self._delete))
        bar.addWidget(button("设为当前查看", "secondary", "eye", self._set_current))
        bar.addWidget(button("发布课表", "primary", "check", self._publish))
        card.add_layout(bar)

        self.table = Table([("id", "ID", 50), ("name", "版本名称", 240),
                            ("status_text", "状态", 90), ("created_at", "创建时间", 150),
                            ("published_at", "发布时间", 150), ("entries", "已排节次", 90),
                            ("plan_hours", "计划节次", 90), ("score", "软约束得分", 100),
                            ("note", "说明", 180)])
        self.table.rowActivated.connect(lambda _: self._set_current())
        card.add(self.table, 1)
        card.add(muted("发布后该版本被标记为「已发布」并锁定，课表调整请在草稿版本中进行。"))
        self.root.addWidget(card, 1)

        info = Card("版本说明")
        info.add(muted("· 新版本：自动排课 / 回滚 / 手动创建都会生成独立版本，互不影响；\n"
                       "· 回滚：以历史版本为蓝本复制出一个新版本，历史记录不会被破坏；\n"
                       "· 对比：可选择任意两个版本，查看哪些课被移动、新增或删除。"))
        self.root.addWidget(info)

    # ------------------------------------------------------------------
    def refresh(self) -> None:
        rows = self.ctx.db.versions()
        cur = self.ctx.current_version_id
        snap = self.ctx.snapshot()
        plan_hours = sum(int(p["weekly_hours"] or 0) for p in snap.plans)
        for r in rows:
            status = {"draft": "草稿", "published": "已发布", "archived": "历史"}.get(
                r["status"], r["status"])
            if r["id"] == cur:
                status += " · 当前"
            r["status_text"] = status
            r["entries"] = self.ctx.db.scalar(
                "SELECT COUNT(*) FROM schedule_entry WHERE version_id=?", (r["id"],))
            r["plan_hours"] = plan_hours
            r["score"] = f'{r["soft_score"]:.0f}'
        self.table.load(rows)

    def _current(self) -> dict | None:
        row = self.table.current_row()
        if not row:
            Toast.show(self, "请先选择一个版本", "error")
        return row

    def _set_current(self) -> None:
        row = self._current()
        if not row:
            return
        self.ctx.set_version(row["id"])
        self.ctx.notify_timetable()
        self.refresh()
        Toast.show(self, f"当前查看版本：{row['name']}", "success")

    def _publish(self) -> None:
        row = self._current()
        if not row:
            return
        n = self.ctx.db.scalar("SELECT COUNT(*) FROM schedule_entry WHERE version_id=?", (row["id"],))
        if not n:
            Toast.show(self, "空版本无法发布", "error")
            return
        if not confirm(self, "发布课表",
                       f"确定把「{row['name']}」发布为正式课表吗？\n"
                       f"发布后其他版本将被标记为历史版本。"):
            return
        self.ctx.service.publish(row["id"])
        self.ctx.set_version(row["id"])
        self.refresh()
        self.ctx.notify_timetable()
        Toast.show(self, "课表已发布", "success")

    def _rollback(self) -> None:
        row = self._current()
        if not row:
            return
        if not confirm(self, "回滚版本",
                       f"将以「{row['name']}」为蓝本生成一个新版本，是否继续？"):
            return
        new_id = self.ctx.service.rollback(row["id"])
        self.ctx.set_version(new_id)
        self.refresh()
        self.ctx.notify_timetable()
        Toast.show(self, f"已回滚，新版本 #{new_id}", "success")

    def _rename(self) -> None:
        row = self._current()
        if not row:
            return
        dlg = FormDialog(self, "重命名版本", [
            {"key": "name", "label": "版本名称", "required": True},
            {"key": "note", "label": "说明"},
        ], values=row)
        if dlg.exec() and dlg.result_values:
            self.ctx.db.update("schedule_version", row["id"], dlg.result_values)
            self.refresh()
            Toast.show(self, "已重命名", "success")

    def _delete(self) -> None:
        row = self._current()
        if not row:
            return
        if row["status"] == "published":
            Toast.show(self, "已发布版本不可删除，请先发布其他版本", "error")
            return
        if not confirm(self, "删除版本",
                       f"确定删除版本「{row['name']}」及其 {row['entries']} 条课表数据吗？",
                       danger=True):
            return
        self.ctx.db.x("DELETE FROM schedule_entry WHERE version_id=?", (row["id"],))
        self.ctx.db.delete("schedule_version", row["id"])
        if self.ctx.current_version_id == row["id"]:
            vers = self.ctx.db.versions()
            self.ctx.set_version(vers[0]["id"] if vers else None)
        self.refresh()
        self.ctx.notify_timetable()
        Toast.show(self, "版本已删除", "success")

    def _compare(self) -> None:
        vers = self.ctx.db.versions()
        if len(vers) < 2:
            Toast.show(self, "至少需要两个版本才能对比", "error")
            return
        cur = self.ctx.current_version_id or vers[0]["id"]
        dlg = CompareDialog(self, self.ctx, cur, vers[0]["id"] if vers[0]["id"] != cur else vers[1]["id"])
        dlg._ctx = self.ctx
        dlg.exec()
