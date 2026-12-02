"""设置页：主题、操作人、显示偏好、数据管理与关于。"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (QCheckBox, QComboBox, QGridLayout, QHBoxLayout, QLabel,
                               QLineEdit, QSpinBox, QVBoxLayout, QWidget)

from core.paths import APP_NAME, app_dir, data_dir, db_path, export_dir, log_dir, resource_path
from ui import theme
from ui.pages.base import Page
from ui.widgets.common import (Card, Toast, button, divider, muted, open_path)


class SettingsPage(Page):
    title = "设置"
    subtitle = "外观主题、操作人、显示偏好与数据管理"

    def build(self) -> None:
        # ---- 外观 ----
        c1 = Card("外观主题", "支持浅色 / 深色两套现代化主题")
        row = QHBoxLayout()
        row.setSpacing(12)
        self.theme_combo = QComboBox()
        self.theme_combo.addItem("浅色主题（推荐）", "light")
        self.theme_combo.addItem("深色主题", "dark")
        idx = self.theme_combo.findData(self.ctx.db.get_setting("theme", "light"))
        if idx >= 0:
            self.theme_combo.setCurrentIndex(idx)
        row.addWidget(QLabel("主题"))
        row.addWidget(self.theme_combo)
        row.addWidget(button("应用主题", "primary", "sun", self._apply_theme))
        row.addStretch(1)
        c1.add_layout(row)
        c1.add(muted("界面规范：圆角 8–12px、8/16/24px 间距栅格、主色 #5B8FF9、"
                     "背景 #F5F7FA；按钮分主 / 次 / 危险三级。"))
        self.root.addWidget(c1)

        # ---- 用户与显示 ----
        c2 = Card("操作人与显示偏好", "调课日志会记录操作人姓名")
        g = QGridLayout()
        g.setHorizontalSpacing(12)
        g.setVerticalSpacing(12)
        g.setColumnStretch(1, 1)
        self.operator_edit = QLineEdit(self.ctx.db.get_setting("operator", "管理员"))
        self.time_spin = QSpinBox()
        self.time_spin.setRange(10, 900)
        self.time_spin.setSuffix(" 秒")
        self.time_spin.setValue(int(self.ctx.db.get_setting("engine_time_limit", "180")))
        g.addWidget(QLabel("操作人"), 0, 0)
        g.addWidget(self.operator_edit, 0, 1)
        g.addWidget(QLabel("排课时间预算"), 1, 0)
        g.addWidget(self.time_spin, 1, 1)
        c2.add_layout(g)
        cb_row = QHBoxLayout()
        self.cb_teacher = QCheckBox("课表显示教师")
        self.cb_room = QCheckBox("课表显示教室")
        self.cb_class = QCheckBox("课表显示班级")
        self.cb_teacher.setChecked(self.ctx.db.get_setting("show_teacher", "1") == "1")
        self.cb_room.setChecked(self.ctx.db.get_setting("show_room", "1") == "1")
        self.cb_class.setChecked(self.ctx.db.get_setting("show_class", "0") == "1")
        for cb in (self.cb_teacher, self.cb_room, self.cb_class):
            cb_row.addWidget(cb)
        cb_row.addStretch(1)
        c2.add_layout(cb_row)
        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        btn_row.addWidget(button("保存设置", "primary", "check", self._save))
        c2.add_layout(btn_row)
        self.root.addWidget(c2)

        # ---- 数据 ----
        c3 = Card("数据管理", "")
        info = QLabel(f"数据库：{db_path()}\n数据目录：{data_dir()}\n导出目录：{export_dir()}\n"
                      f"日志目录：{log_dir()}")
        info.setWordWrap(True)
        info.setStyleSheet(f"color: {theme.c('muted')}; font-size: 12px;")
        c3.add(info)
        c3.addWidget(divider())
        b = QHBoxLayout()
        b.setSpacing(8)
        b.addWidget(button("打开数据目录", "secondary", "file", lambda: open_path(data_dir())))
        b.addWidget(button("打开导出目录", "secondary", "download",
                           lambda: open_path(export_dir())))
        b.addWidget(button("备份数据库", "secondary", "copy", self._backup))
        b.addWidget(button("打开日志", "secondary", "info", lambda: open_path(log_dir())))
        b.addStretch(1)
        c3.add_layout(b)
        c3.add(muted("数据保存在 exe 同级的 data 目录（若无写入权限则退到用户目录），"
                     "关闭程序后重新打开数据仍在。"))
        self.root.addWidget(c3)

        # ---- 关于 ----
        c4 = Card("关于", "")
        c4.add(muted(f"{APP_NAME} · 智能排课系统　版本 1.0.0\n"
                     f"技术栈：Python 3.10+ / PySide6 / SQLite / openpyxl / reportlab / PyInstaller\n"
                     f"程序目录：{app_dir()}\n"
                     f"资源目录：{resource_path('assets')}\n"
                     f"功能范围：PRD 第 3 章 P0 / P1 / P2 全部功能"))
        self.root.addWidget(c4)
        self.root.addStretch(1)

    # ------------------------------------------------------------------
    def _apply_theme(self) -> None:
        name = self.theme_combo.currentData()
        self.ctx.db.set_setting("theme", name)
        if self.mw:
            self.mw.apply_theme(name, persist=False)
        Toast.show(self, "主题已切换", "success")

    def _save(self) -> None:
        db = self.ctx.db
        db.set_setting("operator", self.operator_edit.text().strip() or "管理员")
        db.set_setting("engine_time_limit", self.time_spin.value())
        db.set_setting("show_teacher", "1" if self.cb_teacher.isChecked() else "0")
        db.set_setting("show_room", "1" if self.cb_room.isChecked() else "0")
        db.set_setting("show_class", "1" if self.cb_class.isChecked() else "0")
        Toast.show(self, "设置已保存", "success")

    def _backup(self) -> None:
        path = self.ctx.db.backup("manual")
        Toast.show(self, f"已备份到 {path.name}", "success")
        open_path(path.parent)

    def refresh(self) -> None:
        self.operator_edit.setText(self.ctx.db.get_setting("operator", "管理员"))
