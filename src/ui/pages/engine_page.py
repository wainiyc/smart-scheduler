"""自动排课页：一键排课、实时进度、结果报告与改进建议。"""
from __future__ import annotations

import json
from datetime import datetime

from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtWidgets import (QGridLayout, QHBoxLayout, QLabel, QProgressBar, QScrollArea,
                               QSplitter, QTextBrowser, QVBoxLayout, QWidget)

from core.db import DB
from core.domain import DataSnapshot
from core.engine import EngineOptions, ScheduleEngine
from core.paths import db_path
from core.validator import HARD, Validator
from ui import theme
from ui.pages.base import Page
from ui.widgets.common import (Card, Table, Toast, button, divider, muted, title_label)


class EngineWorker(QThread):
    """在独立线程中执行排课（独立数据库连接，避免跨线程使用 sqlite 连接）。"""

    progress = Signal(int, int, str)
    done = Signal(object, object)   # (ScheduleResult, conflicts)
    failed = Signal(str)

    def __init__(self, term_id: int, options: EngineOptions, parent=None):
        super().__init__(parent)
        self.term_id = term_id
        self.options = options
        self._stop = False

    def cancel(self) -> None:
        self._stop = True

    def run(self) -> None:  # noqa: D401
        try:
            db = DB(db_path())
            snap = DataSnapshot(db, self.term_id)
            engine = ScheduleEngine(snap, self.options)
            last = [-1]

            def cb(done: int, total: int, msg: str) -> None:
                pct = int(done * 100 / max(total, 1))
                if pct != last[0] or msg in ("完成", "准备数据"):
                    last[0] = pct
                    self.progress.emit(done, total, msg)

            result = engine.run(progress=cb, should_stop=lambda: self._stop)
            entries = [{"id": i, "day": e.day, "period": e.period, "class_id": e.class_id,
                        "course_id": e.course_id, "teacher_id": e.teacher_id,
                        "room_id": e.room_id, "plan_id": e.plan_id, "week_parity": 0}
                       for i, e in enumerate(result.entries, 1)]
            conflicts = Validator(snap).validate(entries)
            result.conflicts = conflicts
            db.close()
            self.done.emit(result, conflicts)
        except Exception as exc:  # pragma: no cover
            import traceback

            traceback.print_exc()
            self.failed.emit(str(exc))


class EnginePage(Page):
    title = "自动排课"
    subtitle = "基于教学计划与规则一键生成课表，输出冲突清单与改进建议"

    def build(self) -> None:
        self.worker: EngineWorker | None = None
        split = QSplitter(Qt.Horizontal)
        split.setChildrenCollapsible(False)

        # ---------------- 左：参数 ----------------
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(16)

        card = Card("排课参数", "硬约束优先，软约束优化")
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(12)
        grid.setColumnStretch(1, 1)
        from PySide6.QtWidgets import QComboBox, QLineEdit, QSpinBox

        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("默认：自动排课 yyyy-MM-dd HH:MM")
        self.time_spin = QSpinBox()
        self.time_spin.setRange(10, 900)
        self.time_spin.setSuffix(" 秒")
        self.time_spin.setValue(int(self.ctx.db.get_setting("engine_time_limit", "180")))
        self.level_combo = QComboBox()
        self.level_combo.addItem("标准（推荐）", "normal")
        self.level_combo.addItem("快速（缩短优化时间）", "fast")
        self.level_combo.addItem("深度优化（尽量满足软约束）", "deep")
        for i, (label, w) in enumerate((("版本名称", self.name_edit), ("时间预算", self.time_spin),
                                        ("优化强度", self.level_combo))):
            lb = QLabel(label)
            lb.setObjectName("Muted")
            grid.addWidget(lb, i, 0)
            grid.addWidget(w, i, 1)
        card.add_layout(grid)

        self.btn_start = button("开始自动排课", "primary", "bolt", self.start)
        self.btn_cancel = button("取消", "secondary", "close", self.cancel)
        self.btn_cancel.setEnabled(False)
        row = QHBoxLayout()
        row.addWidget(self.btn_start, 1)
        row.addWidget(self.btn_cancel)
        card.add_layout(row)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        pretty = QProgressBar
        self.progress.setFormat("%p%")
        self.progress.setTextVisible(False)
        card.add(self.progress)
        self.progress_label = QLabel("就绪：尚未运行")
        self.progress_label.setObjectName("Muted")
        card.add(self.progress_label)
        card.add(divider())
        self.log_browser = QTextBrowser()
        self.log_browser.setFixedHeight(104)
        self.log_browser.setStyleSheet(
            f"background: {theme.c('bg')}; border: none; color: {theme.c('muted')};"
            f" font-size: 12px;")
        self.log_browser.setHtml(
            f"<span style='color:{theme.c('muted')}'>运行日志将显示在这里…</span>")
        card.add(self.log_browser)
        ll.addWidget(card)

        tip = Card("算法说明")
        tip.add(muted("① 最紧约束优先的贪心构造 → ② 挤出式修复 → ③ 硬约束安全的局部搜索优化。"
                      "50 班 / 100 教师 / 30 教室规模下通常在 3 分钟内完成。"))
        ll.addWidget(tip)
        ll.addStretch(1)

        # ---------------- 右：结果 ----------------
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(16)

        self.result_card = Card("排课结果", "")
        self.sum_row = QHBoxLayout()
        self.sum_row.setSpacing(24)
        self.lb_placed = self._summary_item("成功排入", "0", theme.c("success"))
        self.lb_unplaced = self._summary_item("未排入", "0", theme.c("danger"))
        self.lb_conflict = self._summary_item("硬冲突", "0", theme.c("warn"))
        self.lb_time = self._summary_item("耗时", "0s", theme.c("primary"))
        for w in (self.lb_placed, self.lb_unplaced, self.lb_conflict, self.lb_time):
            self.sum_row.addWidget(w)
        self.sum_row.addStretch(1)
        self.result_card.add_layout(self.sum_row)
        self.result_card.addWidget(divider())

        tabs_holder = QWidget()
        tl = QVBoxLayout(tabs_holder)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.setSpacing(8)
        tl.addWidget(title_label("未排入清单", 2))
        self.unplaced_table = Table([("class_name", "班级", 120), ("course_name", "课程", 100),
                                     ("teacher_name", "教师", 90), ("hours", "未排节数", 80),
                                     ("reason", "主要原因", 200)])
        self.unplaced_table.setMinimumHeight(150)
        tl.addWidget(self.unplaced_table, 2)
        tl.addWidget(title_label("改进建议", 2))
        self.suggest = QTextBrowser()
        self.suggest.setMinimumHeight(120)
        self.suggest.setStyleSheet(f"border: 1px solid {theme.c('border')}; border-radius: 8px;"
                                   f" background: {theme.c('card')}; padding: 6px;")
        tl.addWidget(self.suggest, 1)
        self.result_card.add(tabs_holder)
        rl.addWidget(self.result_card, 1)

        split.addWidget(left)
        split.addWidget(right)
        split.setSizes([360, 760])
        self.root.addWidget(split, 1)

    def _summary_item(self, label: str, value: str, color: str) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(2)
        val = QLabel(value)
        val.setStyleSheet(f"font-size: 22px; font-weight: 700; color: {color};")
        lb = QLabel(label)
        lb.setObjectName("Muted")
        v.addWidget(val)
        v.addWidget(lb)
        w._value = val  # type: ignore[attr-defined]
        return w

    # ------------------------------------------------------------------
    def refresh(self) -> None:
        pass

    def start(self) -> None:
        term = self.ctx.term()
        if not term:
            Toast.show(self, "请先创建学期", "error")
            return
        if not self.ctx.db.q("SELECT id FROM teaching_plan LIMIT 1"):
            Toast.show(self, "请先录入教学计划", "error")
            return
        level = self.level_combo.currentData()
        limit = float(self.time_spin.value())
        rounds = {"fast": 2500, "normal": 8000, "deep": 20000}.get(level, 8000)
        ratio = {"fast": 0.15, "normal": 0.30, "deep": 0.5}.get(level, 0.3)
        self.name_edit.setText(
            self.name_edit.text().strip()
            or f"自动排课 {datetime.now():%Y-%m-%d %H:%M}")
        opts = EngineOptions(time_limit=limit, optimize_rounds=rounds, optimize_ratio=ratio)

        self.btn_start.setEnabled(False)
        self.btn_cancel.setEnabled(True)
        self.progress.setValue(0)
        self.log_browser.clear()
        self._append_log("开始排课…")
        self.worker = EngineWorker(term["id"], opts, self)
        self.worker.progress.connect(self._on_progress)
        self.worker.done.connect(self._on_done)
        self.worker.failed.connect(self._on_failed)
        self.worker.start()

    def cancel(self) -> None:
        if self.worker and self.worker.isRunning():
            self.worker.cancel()
            self._append_log("已请求取消，等待当前步骤结束…")

    def _on_progress(self, done: int, total: int, msg: str) -> None:
        pct = int(done * 100 / max(total, 1))
        self.progress.setValue(pct)
        self.progress_label.setText(f"{msg}　{done}/{total}（{pct}%）")

    def _append_log(self, text: str) -> None:
        self.log_browser.append(f"· {text}")

    def _on_failed(self, msg: str) -> None:
        self.btn_start.setEnabled(True)
        self.btn_cancel.setEnabled(False)
        self.progress_label.setText("排课失败")
        self._append_log(f"失败：{msg}")
        Toast.show(self, f"排课失败：{msg}", "error")

    def _on_done(self, result, conflicts) -> None:
        self.btn_start.setEnabled(True)
        self.btn_cancel.setEnabled(False)
        self.progress.setValue(100 if not result.cancelled else self.progress.value())

        name = self.name_edit.text().strip() or f"自动排课 {datetime.now():%H:%M}"
        vid = self.ctx.service.create_version(name, note="自动排课生成")
        self.ctx.service.save_result(vid, result, conflicts)
        self.ctx.set_version(vid)
        self.ctx.notify_timetable()

        hard = [c for c in conflicts if c["level"] == HARD]
        self.lb_placed._value.setText(f"{result.placed_hours}/{result.total_hours}")  # type: ignore
        self.lb_unplaced._value.setText(str(result.total_hours - result.placed_hours))  # type: ignore
        self.lb_conflict._value.setText(str(len(hard)))  # type: ignore
        self.lb_time._value.setText(f"{result.elapsed:.1f}s")  # type: ignore
        self.progress_label.setText(
            f"完成：已排 {result.placed_hours}/{result.total_hours} 节，"
            f"耗时 {result.elapsed:.1f}s，软约束得分 {result.soft_score:.0f}")

        for line in result.log:
            self._append_log(line)
        self._append_log(f"已生成版本「{name}」(# {vid})")

        self.unplaced_table.load(result.unplaced)
        if result.suggestions:
            html = "".join(f"<p style='margin:4px 0'>• {s}</p>" for s in result.suggestions)
        else:
            html = "<p style='color:#2FA84F'>✓ 全部课程均已排入，无改进建议。</p>"
        if hard:
            html += ("<p style='color:#E5484D;margin-top:8px'>"
                     f"硬冲突 {len(hard)} 项，详见【统计报表 → 冲突统计】。</p>")
        self.suggest.setHtml(f"<div style='font-size:13px;line-height:1.6'>{html}</div>")
        Toast.show(self, f"排课完成：{result.placed_hours}/{result.total_hours} 节", "success")
