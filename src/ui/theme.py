"""
主题与样式模块：现代化浅色 / 深色主题（QSS）+ 内嵌 SVG 图标加载。

设计规范：圆角 8px、间距 8/16/24px 栅格、主色 #5B8FF9、背景 #F5F7FA；
按钮分主（Primary）/次（Secondary）/危险（Danger）三级；表格深色表头 + 斑马纹。
"""
from __future__ import annotations

from string import Template

from PySide6.QtCore import QByteArray, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from core.paths import resource_path

THEMES: dict[str, dict[str, str]] = {
    "light": {
        "bg": "#F5F7FA",
        "card": "#FFFFFF",
        "border": "#E4E8EF",
        "text": "#1F2937",
        "muted": "#6B7280",
        "primary": "#5B8FF9",
        "primary_dark": "#3A73D9",
        "primary_light": "#EAF2FF",
        "hover": "#F1F5FC",
        "danger": "#E5484D",
        "danger_bg": "#FFF1F0",
        "danger_border": "#FFC9C7",
        "success": "#2FA84F",
        "warn": "#E8A33D",
        "header": "#24405C",
        "alt_row": "#F8FAFD",
        "input": "#FFFFFF",
        "shadow": "rgba(31,41,55,0.06)",
        "sidebar": "#FFFFFF",
        "grid_empty": "#FBFCFE",
        "cell_bg": "#FFFFFF",
    },
    "dark": {
        "bg": "#15181E",
        "card": "#1E232B",
        "border": "#2E3542",
        "text": "#E6EAF2",
        "muted": "#9BA6B8",
        "primary": "#5B8FF9",
        "primary_dark": "#4A7FE8",
        "primary_light": "#22314C",
        "hover": "#252C37",
        "danger": "#F06A6A",
        "danger_bg": "#3A2224",
        "danger_border": "#5C3336",
        "success": "#4ED07A",
        "warn": "#F0B457",
        "header": "#1B2735",
        "alt_row": "#222831",
        "input": "#262C36",
        "shadow": "rgba(0,0,0,0.35)",
        "sidebar": "#1A1E25",
        "grid_empty": "#1B1F26",
        "cell_bg": "#222831",
    },
}

_current = "light"


def set_current(name: str) -> None:
    global _current
    if name in THEMES:
        _current = name


def current() -> str:
    return _current


def colors() -> dict[str, str]:
    return THEMES[_current]


def c(key: str) -> str:
    """取当前主题颜色。"""
    return THEMES[_current].get(key, "#000000")


def is_dark() -> bool:
    return _current == "dark"


_QSS = Template("""
* { outline: 0; }
QWidget {
    font-family: "Microsoft YaHei UI", "Microsoft YaHei", "PingFang SC", sans-serif;
    font-size: 13px;
    color: $text;
}
QMainWindow, #Root { background: $bg; }
#Content { background: $bg; }

/* ---------- 侧边栏 ---------- */
#Sidebar {
    background: $sidebar;
    border-right: 1px solid $border;
}
#BrandName { font-size: 15px; font-weight: 700; color: $text; }
#BrandSub { font-size: 11px; color: $muted; }

/* ---------- 首页作者信息条 ---------- */
#AuthorBanner {
    background: $primary_light;
    border: 1px solid $border;
    border-radius: 10px;
}
#AuthorAvatar {
    background: $primary;
    color: #FFFFFF;
    border-radius: 18px;
    font-size: 17px;
    font-weight: 700;
}
#AuthorName { font-size: 14px; font-weight: 700; color: $text; }
#AuthorMeta { font-size: 11px; color: $muted; }
#AuthorVersion { font-size: 11px; font-weight: 700; color: $primary_dark; }
QPushButton#NavBtn {
    text-align: left;
    padding: 10px 12px;
    border: none;
    border-radius: 8px;
    background: transparent;
    color: $muted;
    font-size: 13px;
}
QPushButton#NavBtn:hover { background: $hover; color: $text; }
QPushButton#NavBtn:checked {
    background: $primary_light;
    color: $primary_dark;
    font-weight: 700;
}
#NavGroup { font-size: 11px; color: $muted; padding: 10px 12px 4px; letter-spacing: 1px; }

/* ---------- 顶栏 ---------- */
#TopBar {
    background: $card;
    border-bottom: 1px solid $border;
}
#PageTitle { font-size: 20px; font-weight: 700; color: $text; }
#PageSub { font-size: 12px; color: $muted; }
#TermPill {
    background: $primary_light;
    color: $primary_dark;
    border-radius: 12px;
    padding: 5px 12px;
    font-size: 12px;
    font-weight: 600;
}
#UserPill {
    background: $bg;
    border: 1px solid $border;
    border-radius: 16px;
    padding: 4px 12px 4px 6px;
    font-size: 12px;
    color: $text;
}
#Avatar {
    background: $primary;
    color: #FFFFFF;
    border-radius: 12px;
    font-weight: 700;
    font-size: 12px;
}

/* ---------- 卡片 ---------- */
#Card {
    background: $card;
    border: 1px solid $border;
    border-radius: 12px;
}
#CardTitle { font-size: 14px; font-weight: 700; color: $text; }
#CardHint { font-size: 12px; color: $muted; }
#StatValue { font-size: 26px; font-weight: 700; color: $text; }
#StatLabel { font-size: 12px; color: $muted; }
#StatDelta { font-size: 11px; color: $muted; }
#Divider { background: $border; max-height: 1px; min-height: 1px; border: none; }
#Muted { color: $muted; }
#H1 { font-size: 16px; font-weight: 700; }
#H2 { font-size: 14px; font-weight: 700; }
#Tag {
    background: $primary_light; color: $primary_dark;
    border-radius: 9px; padding: 2px 8px; font-size: 11px;
}
#TagGray {
    background: $hover; color: $muted;
    border-radius: 9px; padding: 2px 8px; font-size: 11px;
}

/* ---------- 按钮 ---------- */
QPushButton { font-family: inherit; }
QPushButton#Primary {
    background: $primary; color: #FFFFFF; border: none;
    border-radius: 8px; padding: 9px 18px; font-weight: 600;
}
QPushButton#Primary:hover { background: $primary_dark; }
QPushButton#Primary:pressed { background: #3366CC; }
QPushButton#Primary:disabled { background: #C7D4E8; color: #F2F5FA; }
QPushButton#Secondary {
    background: $card; color: $text; border: 1px solid $border;
    border-radius: 8px; padding: 8px 16px;
}
QPushButton#Secondary:hover { border-color: $primary; color: $primary_dark; background: $primary_light; }
QPushButton#Secondary:disabled { color: $muted; border-color: $border; background: $card; }
QPushButton#Danger {
    background: $danger_bg; color: $danger; border: 1px solid $danger_border;
    border-radius: 8px; padding: 8px 16px;
}
QPushButton#Danger:hover { background: $danger; color: #FFFFFF; border-color: $danger; }
QPushButton#Ghost {
    background: transparent; border: none; color: $muted; border-radius: 6px; padding: 5px 8px;
}
QPushButton#Ghost:hover { background: $hover; color: $text; }
QPushButton#Link {
    background: transparent; border: none; color: $primary_dark; padding: 2px 4px;
}
QPushButton#Link:hover { text-decoration: underline; }

/* ---------- 输入控件 ---------- */
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QDateEdit, QTimeEdit, QTextEdit, QPlainTextEdit {
    background: $input; border: 1px solid $border; border-radius: 8px;
    padding: 7px 10px; color: $text; selection-background-color: $primary;
    selection-color: #FFFFFF;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDateEdit:focus, QTimeEdit:focus,
QTextEdit:focus, QPlainTextEdit:focus { border: 1px solid $primary; }
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled { color: $muted; background: $hover; }
QComboBox::drop-down { border: none; width: 22px; }
QComboBox::down-arrow { image: url($arrow); width: 12px; height: 12px; }
QComboBox QAbstractItemView {
    background: $card; border: 1px solid $border; border-radius: 8px;
    selection-background-color: $primary_light; selection-color: $primary_dark;
    padding: 4px; outline: 0;
}
QSpinBox::up-button, QSpinBox::down-button { width: 16px; border: none; background: transparent; }
QDateEdit::drop-down { border: none; width: 22px; }
QCheckBox { spacing: 8px; color: $text; }
QCheckBox::indicator {
    width: 16px; height: 16px; border-radius: 4px;
    border: 1px solid $border; background: $input;
}
QCheckBox::indicator:checked { background: $primary; border-color: $primary; image: url($check); }
QRadioButton { spacing: 8px; }
QRadioButton::indicator { width: 15px; height: 15px; border-radius: 8px; border: 1px solid $border; background: $input; }
QRadioButton::indicator:checked { border: 4px solid $primary; background: $card; }

/* ---------- 表格 ---------- */
QTableView, QTableWidget, QListWidget {
    background: $card; border: 1px solid $border; border-radius: 10px;
    gridline-color: $border; alternate-background-color: $alt_row;
    selection-background-color: $primary_light; selection-color: $text;
}
QTableView::item, QTableWidget::item { padding: 6px 8px; }
QTableView::item:selected, QTableWidget::item:selected {
    background: $primary_light; color: $text;
}
QHeaderView { background: transparent; }
QHeaderView::section {
    background: $header; color: #FFFFFF; padding: 9px 8px; border: none;
    font-weight: 600; font-size: 12px;
}
QHeaderView::section:horizontal { border-right: 1px solid rgba(255,255,255,0.10); }
QTableCornerButton::section { background: $header; border: none; }
QListWidget::item { padding: 8px; border-bottom: 1px solid $border; }
QListWidget::item:selected { background: $primary_light; color: $text; }

/* ---------- 标签页 ---------- */
QTabWidget::pane {
    border: 1px solid $border; border-radius: 10px; background: $card; top: -1px;
}
QTabBar::tab {
    background: transparent; color: $muted; padding: 9px 18px;
    border: none; border-bottom: 2px solid transparent; margin-right: 4px;
}
QTabBar::tab:hover { color: $text; }
QTabBar::tab:selected { color: $primary_dark; border-bottom: 2px solid $primary; font-weight: 700; }

/* ---------- 进度 / 滚动条 ---------- */
QProgressBar {
    border: none; background: $border; border-radius: 6px; height: 12px;
    text-align: center; color: transparent;
}
QProgressBar::chunk { background: $primary; border-radius: 6px; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: $border; border-radius: 5px; min-height: 30px; }
QScrollBar::handle:vertical:hover { background: $muted; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; width: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 2px; }
QScrollBar::handle:horizontal { background: $border; border-radius: 5px; min-width: 30px; }
QScrollBar::handle:horizontal:hover { background: $muted; }

/* ---------- 其他 ---------- */
QToolTip {
    background: $header; color: #FFFFFF; border: none; border-radius: 6px; padding: 6px 8px;
}
QGroupBox {
    border: 1px solid $border; border-radius: 10px; margin-top: 12px; padding-top: 10px;
    background: $card;
}
QGroupBox::title { subcontrol-origin: margin; left: 12px; padding: 0 6px; color: $muted; }
QDialog { background: $bg; }
QSplitter::handle { background: $border; width: 1px; }
#Glass { background: rgba(15, 23, 42, 0.35); }
#DialogCard { background: $card; border-radius: 14px; border: 1px solid $border; }
#Toast {
    background: #1F2937; color: #FFFFFF; border-radius: 10px; padding: 10px 18px;
    font-size: 13px;
}
#ToastSuccess { background: #1E7F42; color: #FFFFFF; border-radius: 10px; padding: 10px 18px; }
#ToastError { background: #C0392B; color: #FFFFFF; border-radius: 10px; padding: 10px 18px; }
#PoolItem { background: $card; border: 1px solid $border; border-radius: 8px; }
""")


def build_qss() -> str:
    arrow = resource_path("assets/icons/chevron-down.svg").as_posix()
    check = resource_path("assets/icons/check.svg").as_posix()
    return _QSS.substitute(**colors(), arrow=arrow, check=check)


# ----------------------------------------------------------------------------
# 图标
# ----------------------------------------------------------------------------
_icon_cache: dict[tuple, QIcon] = {}


def _render_svg(name: str, color: str, size: int) -> QPixmap:
    path = resource_path(f"assets/icons/{name}.svg")
    try:
        text = path.read_text(encoding="utf-8")
    except Exception:
        text = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
                'stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="9"/></svg>')
    text = text.replace("currentColor", color)
    renderer = QSvgRenderer(QByteArray(text.encode("utf-8")))
    scale = 2
    pix = QPixmap(QSize(size * scale, size * scale))
    pix.fill(Qt.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.Antialiasing, True)
    renderer.render(painter)
    painter.end()
    pix.setDevicePixelRatio(scale)
    return pix


def icon(name: str, color: str | None = None, size: int = 18) -> QIcon:
    """加载内嵌 SVG 图标（颜色可替换，打包后不会丢失）。"""
    color = color or c("muted")
    key = (name, color, size)
    if key in _icon_cache:
        return _icon_cache[key]
    ic = QIcon(_render_svg(name, color, size))
    _icon_cache[key] = ic
    return ic


def nav_icon(name: str, size: int = 18) -> QIcon:
    """导航图标：普通态灰色，选中态主色（利用 QIcon 的 On/Off 状态）。"""
    key = ("nav", name, size, _current)
    if key in _icon_cache:
        return _icon_cache[key]
    ic = QIcon()
    ic.addPixmap(_render_svg(name, c("muted"), size), QIcon.Normal, QIcon.Off)
    ic.addPixmap(_render_svg(name, c("primary_dark"), size), QIcon.Normal, QIcon.On)
    ic.addPixmap(_render_svg(name, c("primary_dark"), size), QIcon.Selected, QIcon.On)
    _icon_cache[key] = ic
    return ic


def app_icon() -> QIcon:
    p = resource_path("assets/app.ico")
    if p.exists():
        return QIcon(str(p))
    p2 = resource_path("assets/app.png")
    return QIcon(str(p2)) if p2.exists() else QIcon()


def tinted_qcolor(hex_color: str, alpha: int = 255) -> QColor:
    col = QColor(hex_color)
    col.setAlpha(alpha)
    return col


def clear_cache() -> None:
    _icon_cache.clear()
