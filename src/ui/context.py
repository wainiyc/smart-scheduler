"""应用上下文：数据库、业务服务、当前学期与全局刷新信号。"""
from __future__ import annotations

from PySide6.QtCore import QObject, Signal

from core.db import DB
from core.service import ScheduleService


class AppContext(QObject):
    dataChanged = Signal()        # 基础数据发生变化（班级/教师/课程/规则…）
    timetableChanged = Signal()   # 课表内容发生变化
    versionChanged = Signal(int)  # 当前版本切换

    def __init__(self, db: DB):
        super().__init__()
        self.db = db
        self.service = ScheduleService(db)
        self.current_version_id: int | None = None
        self._init_current_version()

    # ------------------------------------------------------------------
    def _init_current_version(self) -> None:
        term = self.db.current_term()
        if not term:
            return
        published = self.db.published_version(term["id"])
        if published:
            self.current_version_id = published["id"]
        else:
            vers = self.db.versions(term["id"])
            self.current_version_id = vers[0]["id"] if vers else None

    def term(self) -> dict | None:
        return self.db.current_term()

    def snapshot(self):
        return self.service.snapshot()

    def version(self) -> dict | None:
        if not self.current_version_id:
            return None
        return self.db.q1("SELECT * FROM schedule_version WHERE id=?", (self.current_version_id,))

    def set_version(self, vid: int) -> None:
        self.current_version_id = vid
        self.versionChanged.emit(vid)

    def notify_data(self) -> None:
        self.service.invalidate()
        self.dataChanged.emit()

    def notify_timetable(self) -> None:
        self.timetableChanged.emit()

    def operator(self) -> str:
        return self.db.get_setting("operator", "管理员")
