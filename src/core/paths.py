"""
路径与运行环境工具模块。

统一封装：
    resource_path()  —— 读取打包进 exe 的**只读资源**（图标 / QSS / 模板），
                        兼容 PyInstaller --onefile 的 sys._MEIPASS 临时解包目录；
    app_dir()        —— 程序所在目录（打包后是 exe 同级目录，源码运行时是项目根）；
    data_dir()       —— **可写数据目录**（数据库 / 导出文件 / 日志），绝不写入 _MEIPASS。
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

APP_NAME = "SmartScheduler"


def is_frozen() -> bool:
    """是否运行在 PyInstaller 打包后的环境。"""
    return bool(getattr(sys, "frozen", False))


def _bundle_dir() -> Path:
    """只读资源根目录：打包后为 _MEIPASS，源码运行时为 src/ 目录。"""
    if is_frozen():
        base = getattr(sys, "_MEIPASS", None)
        if base:
            return Path(base)
        return Path(sys.executable).resolve().parent
    # 源码运行：本文件位于 src/core/paths.py，资源根应为 src/
    return Path(__file__).resolve().parents[1]


def resource_path(relative: str) -> Path:
    """获取只读资源（assets 等）的绝对路径。"""
    return _bundle_dir() / relative.lstrip("/\\")


def app_dir() -> Path:
    """程序目录：打包后是 exe 所在目录，源码运行时是项目根目录。"""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def _writable(path: Path) -> bool:
    """测试目录是否可写（首次启动时用于选择数据目录）。"""
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / ".write_test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return True
    except Exception:
        return False


_DATA_DIR: Path | None = None


def data_dir() -> Path:
    """
    可写数据目录，优先级：
        1) 环境变量 SMART_SCHEDULER_HOME
        2) exe / 项目 同级的 data/ 目录（便于拷贝整个目录迁移数据）
        3) 用户目录 ~/SmartScheduler/data
        4) 系统临时目录
    """
    global _DATA_DIR
    if _DATA_DIR is not None:
        return _DATA_DIR
    candidates = []
    env = os.environ.get("SMART_SCHEDULER_HOME")
    if env:
        candidates.append(Path(env))
    candidates.append(app_dir() / "data")
    candidates.append(Path.home() / APP_NAME / "data")
    candidates.append(Path(tempfile.gettempdir()) / APP_NAME / "data")
    for cand in candidates:
        if _writable(cand):
            _DATA_DIR = cand
            break
    else:  # pragma: no cover - 理论上不会发生
        _DATA_DIR = Path(tempfile.gettempdir()) / APP_NAME / "data"
        _DATA_DIR.mkdir(parents=True, exist_ok=True)
    return _DATA_DIR


def db_path() -> Path:
    return data_dir() / "scheduler.db"


def export_dir() -> Path:
    p = data_dir() / "exports"
    p.mkdir(parents=True, exist_ok=True)
    return p


def log_dir() -> Path:
    p = data_dir() / "logs"
    p.mkdir(parents=True, exist_ok=True)
    return p


def template_dir() -> Path:
    """导入导出模板目录（可写，首次启动从内置模板复制）。"""
    p = data_dir() / "templates"
    p.mkdir(parents=True, exist_ok=True)
    return p


def setup_logging() -> Path:
    """初始化文件日志，返回日志文件路径。"""
    import logging

    log_file = log_dir() / "app.log"
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=[
            logging.FileHandler(log_file, encoding="utf-8"),
            logging.StreamHandler(sys.stdout) if not is_frozen() else logging.NullHandler(),
        ],
        force=True,
    )
    return log_file
