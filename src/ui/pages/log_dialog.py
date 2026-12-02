"""调课日志 / 强排警告查看窗口。"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QDialog, QHBoxLayout, QTabWidget, QVBoxLayout, QWidget

from core import excel_io
from core.paths import export_dir
from ui.widgets.common import Table, Toast, ask_save_path, button


class LogDialog(QDialog):
    def __init__(self, parent, ctx, version_id: int | None = None):
        super().__init__(parent)
        self.ctx = ctx
        self.version_id = version_id
        self.setWindowTitle("调课日志 / 强排警告")
        self.resize(1080, 620)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 14)
        lay.setSpacing(12)

        self.tabs = QTabWidget()
        self.log_table = Table([("ts", "时间", 150), ("operator", "操作人", 80),
                                ("action", "动作", 110), ("old_pos", "原位置", 250),
                                ("new_pos", "新位置", 250), ("reason", "原因", 200)])
        self.warn_table = Table([("ts", "时间", 150), ("level", "级别", 70),
                                 ("message", "内容", 700)])
        for table, name in ((self.log_table, "调课日志"), (self.warn_table, "强排警告")):
            holder = QWidget()
            v = QVBoxLayout(holder)
            v.setContentsMargins(0, 0, 0, 0)
            v.addWidget(table)
            self.tabs.addTab(holder, name)
        lay.addWidget(self.tabs, 1)

        bar = QHBoxLayout()
        bar.addWidget(button("导出日志", "secondary", "download", self._export))
        bar.addStretch(1)
        bar.addWidget(button("关闭", "primary", None, self.accept))
        lay.addLayout(bar)

        self.log_table.load(ctx.service.logs(version_id, limit=1000))
        self.warn_table.load(ctx.service.warnings(version_id, limit=1000))

    def _export(self) -> None:
        path = ask_save_path(self, str(export_dir() / "调课日志.xlsx"))
        if not path:
            return
        headers, rows = self.log_table.export_data()
        w_headers, w_rows = self.warn_table.export_data()
        excel_io.export_stats_workbook(path, [("调课日志", headers, rows),
                                              ("强排警告", w_headers, w_rows)])
        Toast.show(self, f"已导出：{Path(path).name}", "success")
