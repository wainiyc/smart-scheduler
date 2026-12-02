"""统计与报表：教师课时、班级课时、教室使用率、冲突统计，全部可导出 Excel。"""
from __future__ import annotations

from collections import Counter
from pathlib import Path

from PySide6.QtWidgets import (QComboBox, QHBoxLayout, QLabel, QTabWidget, QVBoxLayout, QWidget)

from core import excel_io
from core.paths import export_dir
from core.validator import HARD, Validator
from ui import theme
from ui.pages.base import Page
from ui.widgets.charts import BarChart
from ui.widgets.common import (Card, StatCard, Table, Toast, ask_save_path, button, divider,
                               muted)


class StatsPage(Page):
    title = "统计与报表"
    subtitle = "教师课时、班级课时、教室使用率与冲突统计，一键导出 Excel"

    def build(self) -> None:
        row = QHBoxLayout()
        row.setSpacing(16)
        self.card_plan = StatCard("计划总课时", "-", "book", "#5B8FF9")
        self.card_done = StatCard("已排课时", "-", "check", "#3FB984")
        self.card_rate = StatCard("排课完成率", "-", "chart", "#F6BD16")
        self.card_conflict = StatCard("硬冲突", "-", "info", "#E5484D")
        for w in (self.card_plan, self.card_done, self.card_rate, self.card_conflict):
            row.addWidget(w)
        self.root.addLayout(row)

        self.tabs = QTabWidget()
        self.root.addWidget(self.tabs, 1)

        # ---- 教师课时 ----
        w1 = QWidget()
        l1 = QVBoxLayout(w1)
        l1.setContentsMargins(12, 12, 12, 12)
        l1.setSpacing(10)
        bar1 = QHBoxLayout()
        bar1.addWidget(muted("统计口径：已排节次 / 教学计划分配节次；日课时用于检查教师负担"), 1)
        bar1.addStretch(1)
        bar1.addWidget(button("导出 Excel", "secondary", "download",
                              lambda: self._export("teacher")))
        l1.addLayout(bar1)
        self.t_teacher = Table([("code", "工号", 80), ("name", "姓名", 90),
                                ("subject", "学科", 90), ("dept", "部门", 100),
                                ("plan_hours", "计划课时", 90), ("scheduled", "已排课时", 90),
                                ("unfilled", "未排", 70), ("load_rate", "完成率", 80),
                                ("max_day", "单日最多", 80), ("avg_day", "日均", 70),
                                ("days_detail", "每日分布", 160)])
        l1.addWidget(self.t_teacher, 1)
        self.tabs.addTab(w1, "教师课时统计")

        # ---- 班级课时 ----
        w2 = QWidget()
        l2 = QVBoxLayout(w2)
        l2.setContentsMargins(12, 12, 12, 12)
        l2.setSpacing(10)
        bar2 = QHBoxLayout()
        self.class_filter = QComboBox()
        self.class_filter.addItem("全部班级", None)
        self.class_filter.currentIndexChanged.connect(self._load_class_stats)
        bar2.addWidget(QLabel("班级筛选"))
        bar2.addWidget(self.class_filter)
        bar2.addStretch(1)
        bar2.addWidget(button("导出 Excel", "secondary", "download",
                              lambda: self._export("class")))
        l2.addLayout(bar2)
        self.t_class = Table([("class_name", "班级", 140), ("course_name", "课程", 110),
                              ("teacher_name", "任课教师", 170), ("plan_hours", "计划课时", 90),
                              ("scheduled", "已排课时", 90), ("diff", "差额", 70),
                              ("rate", "完成率", 80)])
        l2.addWidget(self.t_class, 1)
        self.tabs.addTab(w2, "班级课时统计")

        # ---- 教室使用率 ----
        w3 = QWidget()
        l3 = QVBoxLayout(w3)
        l3.setContentsMargins(12, 12, 12, 12)
        l3.setSpacing(10)
        bar3 = QHBoxLayout()
        bar3.addWidget(muted("使用率 = 已占用节次 / 周可提供节次（天数 × 每日节次）"))
        bar3.addStretch(1)
        bar3.addWidget(button("导出 Excel", "secondary", "download",
                              lambda: self._export("room")))
        l3.addLayout(bar3)
        self.chart_room = BarChart(height=180)
        l3.addWidget(self.chart_room)
        self.t_room = Table([("name", "教室", 170), ("type", "类型", 90), ("capacity", "容量", 70),
                             ("building", "楼栋", 100), ("used", "已用节次", 90),
                             ("total", "可用节次", 90), ("rate", "使用率", 90)])
        l3.addWidget(self.t_room, 1)
        self.tabs.addTab(w3, "教室使用率")

        # ---- 冲突统计 ----
        w4 = QWidget()
        l4 = QVBoxLayout(w4)
        l4.setContentsMargins(12, 12, 12, 12)
        l4.setSpacing(10)
        bar4 = QHBoxLayout()
        self.conflict_summary = QLabel("")
        self.conflict_summary.setObjectName("H2")
        bar4.addWidget(self.conflict_summary)
        bar4.addStretch(1)
        bar4.addWidget(button("重新校验", "secondary", "refresh", self.refresh))
        bar4.addWidget(button("导出 Excel", "secondary", "download",
                              lambda: self._export("conflict")))
        l4.addLayout(bar4)
        self.t_conflict = Table([("level_text", "级别", 70), ("type", "类型", 170),
                                 ("message", "说明", 700)])
        l4.addWidget(self.t_conflict, 1)
        self.tabs.addTab(w4, "冲突统计")

    # ------------------------------------------------------------------
    def refresh(self) -> None:
        ctx = self.ctx
        vid = ctx.current_version_id
        snap = ctx.snapshot()
        entries = ctx.service.entries(vid, refresh=True) if vid else []
        plan_total = sum(int(p["weekly_hours"] or 0) for p in snap.plans)
        done = len(entries)
        conflicts = Validator(snap).validate(entries) if entries else []
        hard = [c for c in conflicts if c["level"] == HARD]

        self.card_plan.set_value(plan_total)
        self.card_done.set_value(done)
        self.card_rate.set_value(f"{done / plan_total * 100:.0f}%" if plan_total else "-")
        self.card_conflict.set_value(len(hard))

        self.t_teacher.load(ctx.service.teacher_stats(vid) if vid else [])
        self._fill_class_filter()
        self._load_class_stats()
        rooms = ctx.service.room_stats(vid) if vid else []
        self.t_room.load(rooms)
        top = rooms[:8]
        self.chart_room.set_data([r["name"].split(" ")[0] for r in top],
                                 [round(r["rate_value"] * 100) for r in top],
                                 theme.c("primary"), "%")
        rows = [{**c, "level_text": "硬冲突" if c["level"] == HARD else "软约束"}
                for c in conflicts]
        self.t_conflict.load(rows)
        by_type = Counter(c["type"] for c in conflicts)
        if conflicts:
            text = "　".join(f"{k} {v}" for k, v in by_type.most_common(6))
            self.conflict_summary.setText(f"共 {len(conflicts)} 项：{text}")
        else:
            self.conflict_summary.setText("✓ 当前课表未检测到冲突")

    def _fill_class_filter(self) -> None:
        cur = self.class_filter.currentData()
        self.class_filter.blockSignals(True)
        self.class_filter.clear()
        self.class_filter.addItem("全部班级", None)
        for c in self.ctx.snapshot().classes.values():
            self.class_filter.addItem(c["name"], c["id"])
        idx = self.class_filter.findData(cur)
        if idx >= 0:
            self.class_filter.setCurrentIndex(idx)
        self.class_filter.blockSignals(False)

    def _load_class_stats(self) -> None:
        vid = self.ctx.current_version_id
        rows = self.ctx.service.class_stats(vid) if vid else []
        cid = self.class_filter.currentData()
        if cid:
            rows = [r for r in rows if r["class_id"] == cid]
        self.t_class.load(rows)

    # ------------------------------------------------------------------
    def _export(self, kind: str) -> None:
        maps = {
            "teacher": ("教师课时统计", self.t_teacher),
            "class": ("班级课时统计", self.t_class),
            "room": ("教室使用率统计", self.t_room),
            "conflict": ("冲突统计", self.t_conflict),
        }
        title, table = maps[kind]
        path = ask_save_path(self, str(export_dir() / f"{title}.xlsx"))
        if not path:
            return
        headers, rows = table.export_data()
        if kind == "conflict":
            excel_io.export_stats_workbook(path, [(title, headers, rows)], title=title)
        else:
            excel_io.export_rows(path, title, headers, rows, title=title)
        Toast.show(self, f"已导出：{Path(path).name}", "success")
