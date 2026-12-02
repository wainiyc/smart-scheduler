"""概览页：数据规模、当前课表完成度、冲突概况、最近动态。"""
from __future__ import annotations

from collections import Counter

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QScrollArea,
                               QVBoxLayout, QWidget)

from core.domain import DAY_NAMES
from core.grid import build_grid
from core.validator import HARD, Validator
from ui import theme
from ui.pages.base import Page
from ui.widgets.charts import BarChart, ProgressRing
from ui.widgets.common import (Card, StatCard, Table, button, divider, muted, tag,
                               title_label)


class DashboardPage(Page):
    title = "概览"
    subtitle = "系统数据规模与当前课表状态"

    def build(self) -> None:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        holder = QWidget()
        self.body = QVBoxLayout(holder)
        self.body.setContentsMargins(0, 0, 6, 0)
        self.body.setSpacing(16)
        scroll.setWidget(holder)
        self.root.addWidget(scroll)

        # ---- 作者信息条（软件首页常驻展示） ----
        author = QFrame()
        author.setObjectName("AuthorBanner")
        author.setFixedHeight(62)
        al = QHBoxLayout(author)
        al.setContentsMargins(14, 8, 18, 8)
        al.setSpacing(12)
        avatar = QLabel("郗")
        avatar.setObjectName("AuthorAvatar")
        avatar.setFixedSize(36, 36)
        avatar.setAlignment(Qt.AlignCenter)
        al.addWidget(avatar)
        atext = QVBoxLayout()
        atext.setSpacing(2)
        name_lb = QLabel("开发者：郗旺")
        name_lb.setObjectName("AuthorName")
        atext.addWidget(name_lb)
        contact = QLabel("联系方式  QQ：2392901134　|　欢迎反馈问题与建议")
        contact.setObjectName("AuthorMeta")
        atext.addWidget(contact)
        al.addLayout(atext)
        al.addStretch(1)
        ver_lb = QLabel("SmartScheduler v1.0.0")
        ver_lb.setObjectName("AuthorVersion")
        al.addWidget(ver_lb)
        self.body.addWidget(author)

        # ---- 统计卡 ----
        row = QHBoxLayout()
        row.setSpacing(16)
        self.card_classes = StatCard("班级", "-", "users", "#5B8FF9")
        self.card_teachers = StatCard("教师", "-", "school", "#3FB984")
        self.card_rooms = StatCard("教室", "-", "grid", "#F6BD16")
        self.card_hours = StatCard("本周已排课时", "-", "calendar", "#7262FD")
        for w in (self.card_classes, self.card_teachers, self.card_rooms, self.card_hours):
            row.addWidget(w)
        self.body.addLayout(row)

        # ---- 中部 ----
        mid = QHBoxLayout()
        mid.setSpacing(16)

        self.card_status = Card("当前课表", "")
        self.status_body = QHBoxLayout()
        self.ring = ProgressRing(size=104)
        self.status_body.addWidget(self.ring)
        info = QVBoxLayout()
        info.setSpacing(6)
        self.version_lb = QLabel("—")
        self.version_lb.setObjectName("H1")
        info.addWidget(self.version_lb)
        self.version_meta = muted("")
        info.addWidget(self.version_meta)
        self.health_lb = QLabel("")
        info.addWidget(self.health_lb)
        info.addStretch(1)
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        btn_row.addWidget(button("查看课表", "secondary", "grid",
                                 lambda: self.mw.goto("timetable") if self.mw else None))
        btn_row.addWidget(button("自动排课", "primary", "bolt",
                                 lambda: self.mw.goto("engine") if self.mw else None))
        btn_row.addStretch(1)
        info.addLayout(btn_row)
        self.status_body.addLayout(info, 1)
        self.card_status.add_layout(self.status_body)
        self.card_status.body().addWidget(divider())
        chart_row = QHBoxLayout()
        chart_row.setSpacing(12)
        self.chart = BarChart(height=132)
        chart_row.addWidget(self.chart, 1)
        self.card_status.add_layout(chart_row)
        self.card_status.add(muted("柱状图：每个星期的课时总量（所有班级合计）"))
        mid.addWidget(self.card_status, 3)

        right = QVBoxLayout()
        right.setSpacing(16)
        self.card_conflict = Card("冲突概况", "")
        self.conflict_holder = QVBoxLayout()
        self.conflict_holder.setSpacing(8)
        self.card_conflict.add_layout(self.conflict_holder)
        self.card_conflict.addWidget(divider())
        self.conflict_list = QVBoxLayout()
        self.conflict_list.setSpacing(4)
        self.card_conflict.add_layout(self.conflict_list)
        self.card_conflict.addWidget(button("查看完整统计", "secondary", "chart",
                                           lambda: self.mw.goto("stats") if self.mw else None))
        right.addWidget(self.card_conflict)
        mid.addLayout(right, 2)
        self.body.addLayout(mid)

        # ---- 最近动态 ----
        card_log = Card("最近调课动态", "")
        card_log.add_header_widget(button("全部日志", "ghost", "file", self._show_all_logs))
        self.log_table = Table([("ts", "时间", 150), ("operator", "操作人", 90),
                                ("action", "动作", 120), ("old_pos", "原位置", 240),
                                ("new_pos", "新位置", 240), ("reason", "原因", 180)])
        self.log_table.setMinimumHeight(200)
        card_log.add(self.log_table)
        self.body.addWidget(card_log)
        self.body.addStretch(1)

    # ------------------------------------------------------------------
    def refresh(self) -> None:
        ctx = self.ctx
        snap = ctx.snapshot()
        vid = ctx.current_version_id
        stats = ctx.service.overview(vid)
        self.card_classes.set_value(stats["classes"])
        self.card_teachers.set_value(stats["teachers"])
        self.card_rooms.set_value(stats["rooms"])
        self.card_hours.set_value(f'{stats["scheduled"]}/{stats["plan_hours"]}')

        ver = ctx.version()
        entries = ctx.service.entries(vid) if vid else []
        if ver:
            total = stats["plan_hours"] or 1
            self.ring.set_value(len(entries) / total,
                                f"{len(entries) / total * 100:.0f}%",
                                theme.c("success") if len(entries) >= total else theme.c("primary"))
            self.version_lb.setText(ver["name"])
            status_text = {"draft": "草稿", "published": "已发布", "archived": "历史版本"}.get(
                ver["status"], ver["status"])
            self.version_meta.setText(
                f"版本 #{ver['id']}　状态：{status_text}　创建：{ver['created_at'] or '-'}")
            conflicts = Validator(snap).validate(entries)
            hard = [c for c in conflicts if c["level"] == HARD]
            self.health_lb.setText(
                f"硬冲突 {len(hard)} 项　软约束提醒 {len(conflicts) - len(hard)} 项")
            self.health_lb.setStyleSheet(
                f"color: {theme.c('danger') if hard else theme.c('success')}; font-weight: 600;")
            self._render_conflicts(conflicts)
        else:
            self.version_lb.setText("尚无课表版本")
            self.version_meta.setText("请先执行自动排课或手动创建版本")
            self.ring.set_value(0, "0%")
            self._render_conflicts([])

        # 日课时分布
        grid = build_grid(snap, entries, "class", None, 0)
        per_day = Counter()
        for (day, _per), lst in grid.items():
            per_day[day] += len(lst)
        self.chart.set_data([DAY_NAMES[d - 1] for d in snap.days],
                            [per_day.get(d, 0) for d in snap.days], theme.c("primary"), " 节")

        self.log_table.load(ctx.service.logs(vid, limit=12))

    def _render_conflicts(self, conflicts: list[dict]) -> None:
        while self.conflict_holder.count():
            item = self.conflict_holder.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        while self.conflict_list.count():
            item = self.conflict_list.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        hard = [c for c in conflicts if c["level"] == HARD]
        soft = [c for c in conflicts if c["level"] != HARD]
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(self._pill("硬冲突", len(hard), theme.c("danger")))
        row.addWidget(self._pill("软约束提醒", len(soft), theme.c("warn")))
        row.addWidget(self._pill("检查项", "6+10", theme.c("primary")))
        row.addStretch(1)
        self.conflict_holder.addLayout(row)
        if not conflicts:
            self.conflict_list.addWidget(muted("✓ 当前课表未发现任何硬冲突，软约束全部满足。"))
            return
        for c in conflicts[:5]:
            lb = QLabel(("● " if c["level"] == HARD else "○ ") + c["message"])
            lb.setWordWrap(True)
            lb.setStyleSheet(f"color: {theme.c('danger') if c['level'] == HARD else theme.c('muted')};"
                             f" font-size: 12px;")
            self.conflict_list.addWidget(lb)

    def _pill(self, label: str, value, color: str) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        v = QLabel(str(value))
        v.setStyleSheet(f"color: {color}; font-size: 20px; font-weight: 700;")
        lb = QLabel(label)
        lb.setObjectName("Muted")
        lay.addWidget(v)
        lay.addWidget(lb)
        return w

    def _show_all_logs(self) -> None:
        from ui.pages.log_dialog import LogDialog

        LogDialog(self, self.ctx, self.ctx.current_version_id).exec()
