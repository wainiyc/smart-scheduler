"""通用 CRUD 页签：搜索 + 表格 + 新增/编辑/删除/导入/导出/模板下载。"""
from __future__ import annotations

from pathlib import Path
from typing import Callable

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QLineEdit, QMessageBox, QTextEdit,
                               QVBoxLayout, QWidget)

from core import excel_io
from core.paths import export_dir
from ui import theme
from ui.widgets.common import (BusyDialog, FormDialog, Table, Toast, ask_open_path,
                               ask_save_path, button, confirm)


class CrudTab(QWidget):
    """
    通用数据维护页签。

    参数：
        table       —— 数据库表名（默认保存行为）
        columns     —— [(key, 标题, 宽度)]
        loader      —— () -> list[dict]
        fields_fn   —— (row|None) -> 表单项列表
        transform   —— (values, row|None) -> dict（保存前转换，默认原样）
        import_kind —— Excel 导入类型（teacher/klass/student/course/room/plan/grade/period）
        search_keys —— 参与搜索的字段
        extra       —— [(按钮文字, 图标, 回调)] 额外工具栏按钮
        delete_check—— (row) -> 错误提示 or None
    """

    changed = Signal()

    def __init__(self, ctx, table: str, columns: list[tuple[str, str, int]],
                 loader: Callable[[], list[dict]], fields_fn: Callable,
                 *, title: str = "", import_kind: str | None = None,
                 search_keys: tuple[str, ...] = (), extra: list[tuple] | None = None,
                 transform: Callable | None = None,
                 delete_check: Callable | None = None,
                 form_width: int = 460, compact: bool = False, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.table = table
        self.columns = columns
        self.loader = loader
        self.fields_fn = fields_fn
        self.import_kind = import_kind
        self.search_keys = search_keys
        self.transform = transform
        self.delete_check = delete_check
        self.form_width = form_width
        self.compact = compact
        self._rows: list[dict] = []

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索…")
        self.search.setFixedWidth(130 if compact else 200)
        self.search.textChanged.connect(self._apply_filter)
        bar.addWidget(self.search)
        bar.addStretch(1)
        for text, icon_name, cb in (extra or []):
            bar.addWidget(button(text, "secondary", icon_name, cb))
        icon_only = []
        if import_kind:
            b_tpl = button("下载模板", "ghost", "file", lambda: self._template(import_kind))
            b_tpl.setToolTip("下载 Excel 导入模板")
            bar.addWidget(b_tpl)
            b_imp = button("导入", "secondary", "upload", lambda: self._import(import_kind))
            b_imp.setToolTip("从 Excel 批量导入")
            bar.addWidget(b_imp)
            icon_only += [b_tpl, b_imp]
        b_exp = button("导出", "secondary", "download", self._export)
        b_exp.setToolTip("导出为 Excel")
        bar.addWidget(b_exp)
        icon_only.append(b_exp)
        bar.addWidget(button("删除", "danger", "trash", self._delete))
        bar.addWidget(button("编辑", "secondary", "edit", self._edit))
        bar.addWidget(button("新增", "primary", "plus", self._add))
        if compact:
            for b in icon_only:
                b.setText("")
                b.setFixedSize(32, 32)
                b.setIconSize(QSize(16, 16))
        lay.addLayout(bar)

        self.table = Table(columns)
        self.table.rowActivated.connect(lambda _: self._edit())
        lay.addWidget(self.table, 1)

        foot = QHBoxLayout()
        self.count_label = QLabel("共 0 条")
        self.count_label.setObjectName("Muted")
        foot.addWidget(self.count_label)
        foot.addStretch(1)
        lay.addLayout(foot)

    # ------------------------------------------------------------------
    def refresh(self) -> None:
        try:
            self._rows = self.loader()
        except Exception as exc:  # pragma: no cover
            self._rows = []
            Toast.show(self, f"数据加载失败：{exc}", "error")
        self._apply_filter()

    def _apply_filter(self) -> None:
        kw = self.search.text().strip()
        rows = self._rows
        if kw and self.search_keys:
            rows = [r for r in rows
                    if any(kw in str(r.get(k, "")) for k in self.search_keys)]
        self.table.load(rows)
        self.count_label.setText(f"共 {len(rows)} 条" + (f"（筛选自 {len(self._rows)} 条）"
                                                       if len(rows) != len(self._rows) else ""))

    # ------------------------------------------------------------------
    def _add(self) -> None:
        dlg = FormDialog(self, "新增记录", self.fields_fn(None), width=self.form_width)
        if dlg.exec() and dlg.result_values is not None:
            if self._save(dlg.result_values, None):
                Toast.show(self, "新增成功", "success")
                self.refresh()
                self.changed.emit()
                self.ctx.notify_data()

    def _edit(self) -> None:
        row = self.table.current_row()
        if not row:
            Toast.show(self, "请先选择一行", "error")
            return
        dlg = FormDialog(self, "编辑记录", self.fields_fn(row), values=row, width=self.form_width)
        if dlg.exec() and dlg.result_values is not None:
            if self._save(dlg.result_values, row):
                Toast.show(self, "修改已保存", "success")
                self.refresh()
                self.changed.emit()
                self.ctx.notify_data()

    def _save(self, values: dict, row: dict | None) -> bool:
        try:
            data = self.transform(values, row) if self.transform else dict(values)
            if row:
                self.ctx.db.update(self.table, row["id"], data)
            else:
                self.ctx.db.insert(self.table, data)
            return True
        except Exception as exc:
            Toast.show(self, f"保存失败：{exc}", "error")
            return False

    def _delete(self) -> None:
        row = self.table.current_row()
        if not row:
            Toast.show(self, "请先选择一行", "error")
            return
        if self.delete_check:
            msg = self.delete_check(row)
            if msg:
                Toast.show(self, msg, "error")
                return
        name = row.get("name") or row.get("课程名称") or f"#{row.get('id')}"
        if not confirm(self, "确认删除", f"确定要删除「{name}」吗？该操作不可撤销。", danger=True):
            return
        try:
            self.ctx.db.delete(self.table, row["id"])
            Toast.show(self, "已删除", "success")
            self.refresh()
            self.changed.emit()
            self.ctx.notify_data()
        except Exception as exc:
            Toast.show(self, f"删除失败：{exc}", "error")

    # ------------------------------------------------------------------
    def _template(self, kind: str) -> None:
        schema = excel_io.IMPORT_SCHEMAS[kind]
        path = ask_save_path(self, str(export_dir() / f"{schema['label']}导入模板.xlsx"))
        if not path:
            return
        excel_io.export_import_template(kind, path)
        Toast.show(self, f"模板已保存：{Path(path).name}", "success")

    def _import(self, kind: str) -> None:
        path = ask_open_path(self)
        if not path:
            return
        busy = BusyDialog(self, "正在导入…")
        busy.show()
        try:
            added, updated, errors = excel_io.import_into_db(self.ctx.db, kind, path)
        finally:
            busy.close()
        self.refresh()
        self.changed.emit()
        self.ctx.notify_data()
        text = f"导入完成：新增 {added} 条，更新 {updated} 条"
        if errors:
            dlg = QMessageBox(self)
            dlg.setWindowTitle("导入结果")
            dlg.setIcon(QMessageBox.Warning)
            dlg.setText(text)
            dlg.setDetailedText("\n".join(errors[:80]))
            dlg.exec()
        else:
            Toast.show(self, text, "success")

    def _export(self) -> None:
        path = ask_save_path(self, str(export_dir() / f"{self.table}导出.xlsx"))
        if not path:
            return
        headers, data = self.table.export_data()
        excel_io.export_rows(path, self.table, headers, data, title=f"{self.table} 数据导出")
        Toast.show(self, f"已导出：{Path(path).name}", "success")
