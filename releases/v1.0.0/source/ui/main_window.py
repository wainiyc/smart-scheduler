"""主窗口：左侧导航 + 顶部信息栏 + 右侧内容区（QStackedWidget）。"""
from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QButtonGroup, QFrame, QHBoxLayout, QLabel, QMainWindow,
                               QPushButton, QStackedWidget, QVBoxLayout, QWidget)

from ui import theme
from ui.context import AppContext
from ui.pages.course_page import CoursePage
from ui.pages.dashboard import DashboardPage
from ui.pages.engine_page import EnginePage
from ui.pages.export_page import ExportPage
from ui.pages.mobile_page import MobilePage
from ui.pages.org_page import OrgPage
from ui.pages.plan_page import PlanPage
from ui.pages.rules_page import RulesPage
from ui.pages.settings_page import SettingsPage
from ui.pages.stats_page import StatsPage
from ui.pages.term_page import TermPage
from ui.pages.timetable_page import TimetablePage
from ui.pages.version_page import VersionPage
from ui.widgets.common import Toast, button

NAV = [
    ("group", "总览", ""),
    ("dashboard", "概览", "dashboard"),
    ("group", "基础数据", ""),
    ("term", "学期与作息", "calendar"),
    ("org", "组织与人员", "users"),
    ("course", "课程与教室", "book"),
    ("plan", "教学计划", "layers"),
    ("group", "排课", ""),
    ("rules", "排课规则", "rule"),
    ("engine", "自动排课", "bolt"),
    ("timetable", "课表调整", "grid"),
    ("group", "输出", ""),
    ("version", "发布与版本", "check"),
    ("export", "导出中心", "download"),
    ("stats", "统计报表", "chart"),
    ("group", "其他", ""),
    ("mobile", "移动端预览", "mobile"),
    ("settings", "设置", "settings"),
]

PAGE_CLASSES = {
    "dashboard": DashboardPage,
    "term": TermPage,
    "org": OrgPage,
    "course": CoursePage,
    "plan": PlanPage,
    "rules": RulesPage,
    "engine": EnginePage,
    "timetable": TimetablePage,
    "version": VersionPage,
    "export": ExportPage,
    "stats": StatsPage,
    "mobile": MobilePage,
    "settings": SettingsPage,
}


class MainWindow(QMainWindow):
    def __init__(self, ctx: AppContext):
        super().__init__()
        self.ctx = ctx
        self.pages: dict[str, QWidget] = {}
        self.nav_buttons: dict[str, QPushButton] = {}
        self.current_key: str | None = None
        self.setWindowTitle("智能排课系统 · SmartScheduler")
        self.setWindowIcon(theme.app_icon())
        self.resize(1440, 900)
        self.setMinimumSize(1180, 760)
        self._build()
        self.apply_theme(ctx.db.get_setting("theme", "light"), persist=False)
        self.goto("dashboard")
        self.ctx.dataChanged.connect(self._on_data_changed)
        self.ctx.timetableChanged.connect(self._on_timetable_changed)
        self.ctx.versionChanged.connect(lambda _: self._update_topbar())

    # ------------------------------------------------------------------
    def _build(self) -> None:
        root = QWidget()
        root.setObjectName("Root")
        self.setCentralWidget(root)
        outer = QHBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # ---------------- 侧边栏 ----------------
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(212)
        sl = QVBoxLayout(sidebar)
        sl.setContentsMargins(12, 16, 12, 12)
        sl.setSpacing(2)

        brand = QHBoxLayout()
        brand.setSpacing(10)
        logo = QLabel()
        logo.setPixmap(theme.icon("logo", theme.c("primary"), 30).pixmap(30, 30))
        brand.addWidget(logo)
        btext = QVBoxLayout()
        btext.setSpacing(0)
        name = QLabel("智能排课")
        name.setObjectName("BrandName")
        sub = QLabel("SmartScheduler")
        sub.setObjectName("BrandSub")
        btext.addWidget(name)
        btext.addWidget(sub)
        brand.addLayout(btext)
        brand.addStretch(1)
        sl.addLayout(brand)
        sl.addSpacing(14)

        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        for key, label, icon_name in NAV:
            if key == "group":
                lb = QLabel(label)
                lb.setObjectName("NavGroup")
                sl.addWidget(lb)
                continue
            btn = QPushButton(f"  {label}")
            btn.setObjectName("NavBtn")
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setFixedHeight(38)
            btn.setIcon(theme.nav_icon(icon_name, 18))
            btn.setIconSize(QSize(18, 18))
            btn.clicked.connect(lambda _=False, k=key: self.goto(k))
            self.nav_group.addButton(btn)
            self.nav_buttons[key] = btn
            sl.addWidget(btn)
        sl.addStretch(1)

        # 底部：主题切换
        bottom = QHBoxLayout()
        bottom.setSpacing(8)
        self.theme_btn = button("深色模式", "ghost", "moon", self._toggle_theme)
        bottom.addWidget(self.theme_btn)
        bottom.addStretch(1)
        ver = QLabel("v1.0.0")
        ver.setObjectName("BrandSub")
        bottom.addWidget(ver)
        sl.addLayout(bottom)
        outer.addWidget(sidebar)

        # ---------------- 右侧 ----------------
        right = QWidget()
        right.setObjectName("Content")
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(0)

        topbar = QFrame()
        topbar.setObjectName("TopBar")
        topbar.setFixedHeight(70)
        tl = QHBoxLayout(topbar)
        tl.setContentsMargins(24, 12, 24, 12)
        tl.setSpacing(12)
        titles = QVBoxLayout()
        titles.setSpacing(2)
        self.title_lb = QLabel("概览")
        self.title_lb.setObjectName("PageTitle")
        self.sub_lb = QLabel("")
        self.sub_lb.setObjectName("PageSub")
        titles.addWidget(self.title_lb)
        titles.addWidget(self.sub_lb)
        tl.addLayout(titles)
        tl.addStretch(1)

        self.term_pill = QLabel("未设置学期")
        self.term_pill.setObjectName("TermPill")
        tl.addWidget(self.term_pill)
        self.date_lb = QLabel(datetime.now().strftime("%Y-%m-%d"))
        self.date_lb.setObjectName("PageSub")
        tl.addWidget(self.date_lb)

        user = QWidget()
        user.setObjectName("UserPill")
        ul = QHBoxLayout(user)
        ul.setContentsMargins(4, 3, 12, 3)
        ul.setSpacing(8)
        avatar = QLabel((self.ctx.operator() or "管")[:1])
        avatar.setObjectName("Avatar")
        avatar.setFixedSize(24, 24)
        avatar.setAlignment(Qt.AlignCenter)
        ul.addWidget(avatar)
        uname = QLabel(self.ctx.operator())
        uname.setObjectName("PageSub")
        ul.addWidget(uname)
        self.user_name = uname
        tl.addWidget(user)
        rl.addWidget(topbar)

        self.stack = QStackedWidget()
        rl.addWidget(self.stack, 1)
        outer.addWidget(right, 1)

        # ---------------- 页面 ----------------
        for key, cls in PAGE_CLASSES.items():
            page = cls(self.ctx, self)
            self.pages[key] = page
            self.stack.addWidget(page)

    # ------------------------------------------------------------------
    def goto(self, key: str) -> None:
        page = self.pages.get(key)
        if page is None:
            return
        self.current_key = key
        btn = self.nav_buttons.get(key)
        if btn and not btn.isChecked():
            btn.setChecked(True)
        self.stack.setCurrentWidget(page)
        self.title_lb.setText(getattr(page, "title", ""))
        self.sub_lb.setText(getattr(page, "subtitle", ""))
        try:
            page.on_show()
        except Exception as exc:  # pragma: no cover
            import logging

            logging.getLogger(__name__).exception("页面刷新失败：%s", exc)
            Toast.show(self, f"页面加载异常：{exc}", "error")
        self._update_topbar()

    def _update_topbar(self) -> None:
        term = self.ctx.term()
        ver = self.ctx.version()
        text = term["name"] if term else "未设置学期"
        if ver:
            status = {"draft": "草稿", "published": "已发布", "archived": "历史"}.get(
                ver["status"], ver["status"])
            text += f"　|　{ver['name']}（{status}）"
        self.term_pill.setText(text)
        self.user_name.setText(self.ctx.operator())

    # ------------------------------------------------------------------
    def apply_theme(self, name: str, persist: bool = True) -> None:
        theme.set_current(name)
        if persist:
            self.ctx.db.set_setting("theme", name)
        app = self.window().windowHandle()
        from PySide6.QtWidgets import QApplication

        QApplication.instance().setStyleSheet(theme.build_qss())
        # 重新设置导航图标（颜色随主题变化）
        for key, label, icon_name in NAV:
            if key == "group":
                continue
            btn = self.nav_buttons.get(key)
            if btn:
                btn.setIcon(theme.nav_icon(icon_name, 18))
        self.theme_btn.setText("浅色模式" if theme.is_dark() else "深色模式")
        self.theme_btn.setIcon(theme.icon("sun" if theme.is_dark() else "moon",
                                          theme.c("muted"), 16))
        self._update_topbar()
        # 刷新当前页面（图表等自绘控件需要重绘）
        if self.current_key and self.current_key in self.pages:
            page = self.pages[self.current_key]
            try:
                page.refresh()
            except Exception:
                pass

    def _toggle_theme(self) -> None:
        self.apply_theme("light" if theme.is_dark() else "dark")

    # ------------------------------------------------------------------
    def _on_data_changed(self) -> None:
        self._update_topbar()
        key = self.current_key
        if key and key in self.pages:
            try:
                self.pages[key].refresh()
            except Exception:
                pass

    def _on_timetable_changed(self) -> None:
        self._update_topbar()

    def reload_context(self) -> None:
        """学期切换后重新加载上下文数据。"""
        self.ctx.service.invalidate()
        self.ctx._init_current_version()
        self.ctx.dataChanged.emit()
        self.goto(self.current_key or "dashboard")

    def closeEvent(self, event) -> None:
        try:
            mobile = self.pages.get("mobile")
            if mobile and hasattr(mobile, "cleanup"):
                mobile.cleanup()
        except Exception:
            pass
        self.ctx.db.close()
        super().closeEvent(event)
