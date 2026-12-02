"""
智能排课系统 SmartScheduler —— 程序入口。

源码调试：  python src/main.py
打包运行：  dist\\SmartScheduler.exe
"""
from __future__ import annotations

import sys
import traceback
from pathlib import Path

# 保证以 `python src/main.py` 方式运行时可以 import core / ui 包
BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QFont  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from core.db import DB, seed_if_empty  # noqa: E402
from core.paths import APP_NAME, db_path, setup_logging  # noqa: E402
from ui import theme  # noqa: E402
from ui.context import AppContext  # noqa: E402
from ui.main_window import MainWindow  # noqa: E402


def _excepthook(exc_type, exc, tb) -> None:
    """全局异常兜底：写日志 + 弹窗，避免打包后无控制台时静默崩溃。"""
    text = "".join(traceback.format_exception(exc_type, exc, tb))
    import logging

    logging.getLogger("uncaught").error(text)
    try:
        QMessageBox.critical(None, "程序异常", f"发生未处理的错误：\n\n{exc}\n\n"
                                               "详细信息已写入日志目录。")
    except Exception:
        pass


def main() -> int:
    setup_logging()
    sys.excepthook = _excepthook

    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName("SmartScheduler")
    app.setStyle("Fusion")
    app.setWindowIcon(theme.app_icon())

    # 首次启动：自动建库 + 载入示例数据 + 生成示例课表
    db = DB(db_path())
    created = seed_if_empty(db)

    theme.set_current(db.get_setting("theme", "light"))
    font = QFont("Microsoft YaHei UI", 9)
    app.setFont(font)
    app.setStyleSheet(theme.build_qss())

    ctx = AppContext(db)
    win = MainWindow(ctx)
    win.show()
    if created:
        from ui.widgets.common import Toast

        Toast.show(win, "首次启动：已自动建库并载入示例数据（6 班 / 12 教师 / 10 教室）",
                   "success", 4200)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
