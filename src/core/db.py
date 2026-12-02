"""
SQLite 数据访问层。

包含：
    * 完整建表脚本（学期 / 作息 / 组织人员 / 课程教室 / 教学计划 / 排课规则 /
      课表版本 / 调课日志 / 警告日志 / 设置）
    * 通用查询封装（q / q1 / x / insert / update / delete）
    * 首次启动的示例数据初始化（seed_if_empty）
"""
from __future__ import annotations

import json
import shutil
import sqlite3
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

from .paths import db_path

SCHEMA = """
PRAGMA journal_mode=WAL;

-- 全局键值设置
CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

-- 学期
CREATE TABLE IF NOT EXISTS term (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL,
    start_date  TEXT DEFAULT '',
    end_date    TEXT DEFAULT '',
    weeks       INTEGER DEFAULT 20,
    week_cycle  INTEGER DEFAULT 1,   -- 1=每周同表 2=单双周
    is_current  INTEGER DEFAULT 0,
    note        TEXT DEFAULT ''
);

-- 作息节次（is_break=1 表示大课间/午休等不排课时段，teach_index=0）
CREATE TABLE IF NOT EXISTS period (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    term_id     INTEGER NOT NULL,
    seq         INTEGER NOT NULL,
    name        TEXT NOT NULL,
    start_time  TEXT DEFAULT '',
    end_time    TEXT DEFAULT '',
    is_break    INTEGER DEFAULT 0,
    teach_index INTEGER DEFAULT 0
);

-- 年级 / 专业
CREATE TABLE IF NOT EXISTS grade (
    id   INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    note TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS major (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    grade_id INTEGER,
    name     TEXT NOT NULL,
    note     TEXT DEFAULT ''
);

-- 班级
CREATE TABLE IF NOT EXISTS klass (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    name            TEXT NOT NULL,
    grade_id        INTEGER,
    major_id        INTEGER,
    student_count   INTEGER DEFAULT 40,
    head_teacher_id INTEGER,
    room_id         INTEGER,
    note            TEXT DEFAULT ''
);

-- 教师
CREATE TABLE IF NOT EXISTS teacher (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    code        TEXT DEFAULT '',
    name        TEXT NOT NULL,
    subject     TEXT DEFAULT '',
    dept        TEXT DEFAULT '',
    max_per_day INTEGER DEFAULT 6,
    note        TEXT DEFAULT ''
);

-- 走班教学班
CREATE TABLE IF NOT EXISTS teaching_class (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL,
    course_id  INTEGER,
    teacher_id INTEGER,
    room_id    INTEGER,
    note       TEXT DEFAULT ''
);

-- 学生
CREATE TABLE IF NOT EXISTS student (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    sno               TEXT DEFAULT '',
    name              TEXT NOT NULL,
    gender            TEXT DEFAULT '',
    class_id          INTEGER,
    teaching_class_id INTEGER,
    note              TEXT DEFAULT ''
);

-- 课程 / 教室
CREATE TABLE IF NOT EXISTS course (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    name           TEXT NOT NULL,
    type           TEXT DEFAULT '必修',
    default_weekly INTEGER DEFAULT 1,
    room_type      TEXT DEFAULT '',
    color          TEXT DEFAULT '#5B8FF9',
    note           TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS room (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    name     TEXT NOT NULL,
    type     TEXT DEFAULT '普通',
    capacity INTEGER DEFAULT 50,
    building TEXT DEFAULT '',
    note     TEXT DEFAULT ''
);

-- 教室类型 × 课程类型 兼容关系
CREATE TABLE IF NOT EXISTS room_course_compat (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    course_type TEXT NOT NULL,
    room_type   TEXT NOT NULL,
    allow       INTEGER DEFAULT 1,
    UNIQUE(course_type, room_type)
);

-- 教学计划
CREATE TABLE IF NOT EXISTS teaching_plan (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    term_id      INTEGER NOT NULL,
    class_id     INTEGER NOT NULL,
    course_id    INTEGER NOT NULL,
    weekly_hours INTEGER DEFAULT 1,
    note         TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS plan_teacher (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    plan_id    INTEGER NOT NULL,
    teacher_id INTEGER NOT NULL,
    hours      INTEGER DEFAULT 0
);

-- 禁排规则：scope=teacher/class/room/course；day/period 为 NULL 表示"每天"/"全天"
CREATE TABLE IF NOT EXISTS rule_unavail (
    id     INTEGER PRIMARY KEY AUTOINCREMENT,
    scope  TEXT NOT NULL,
    ref_id INTEGER NOT NULL,
    day    INTEGER,
    period INTEGER,
    reason TEXT DEFAULT ''
);

-- 预排 / 固定课
CREATE TABLE IF NOT EXISTS preassign (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    term_id    INTEGER NOT NULL,
    class_id   INTEGER NOT NULL,
    course_id  INTEGER NOT NULL,
    teacher_id INTEGER,
    room_id    INTEGER,
    day        INTEGER NOT NULL,
    period     INTEGER NOT NULL,
    note       TEXT DEFAULT ''
);

-- 连堂规则
CREATE TABLE IF NOT EXISTS rule_double (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    plan_id INTEGER NOT NULL,
    length  INTEGER DEFAULT 2
);

-- 教师互斥（不能同节）
CREATE TABLE IF NOT EXISTS rule_mutex_teacher (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    teacher_a INTEGER NOT NULL,
    teacher_b INTEGER NOT NULL,
    note      TEXT DEFAULT ''
);

-- 课程互斥（同班不能同天）
CREATE TABLE IF NOT EXISTS rule_mutex_course (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    course_a  INTEGER NOT NULL,
    course_b  INTEGER NOT NULL,
    class_id  INTEGER,
    note      TEXT DEFAULT ''
);

-- 课时分布偏好
CREATE TABLE IF NOT EXISTS rule_pref (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    class_id    INTEGER NOT NULL,
    max_per_day INTEGER DEFAULT 7,
    even_spread INTEGER DEFAULT 1
);

-- 课表版本
CREATE TABLE IF NOT EXISTS schedule_version (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    term_id      INTEGER NOT NULL,
    name         TEXT NOT NULL,
    status       TEXT DEFAULT 'draft',      -- draft / published / archived
    created_at   TEXT DEFAULT '',
    published_at TEXT DEFAULT '',
    soft_score   REAL DEFAULT 0,
    report       TEXT DEFAULT '',
    note         TEXT DEFAULT ''
);

-- 课表条目
CREATE TABLE IF NOT EXISTS schedule_entry (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    version_id  INTEGER NOT NULL,
    day         INTEGER NOT NULL,
    period      INTEGER NOT NULL,
    class_id    INTEGER NOT NULL,
    course_id   INTEGER NOT NULL,
    teacher_id  INTEGER,
    room_id     INTEGER,
    plan_id     INTEGER,
    week_parity INTEGER DEFAULT 0,          -- 0=每周 1=单周 2=双周
    locked      INTEGER DEFAULT 0,
    strong      INTEGER DEFAULT 0           -- 强排标记
);
CREATE INDEX IF NOT EXISTS idx_entry_ver ON schedule_entry(version_id);

-- 调课日志
CREATE TABLE IF NOT EXISTS adjust_log (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    version_id INTEGER,
    ts         TEXT DEFAULT '',
    operator   TEXT DEFAULT '',
    action     TEXT DEFAULT '',
    old_pos    TEXT DEFAULT '',
    new_pos    TEXT DEFAULT '',
    reason     TEXT DEFAULT ''
);

-- 警告日志（强排/冲突）
CREATE TABLE IF NOT EXISTS warn_log (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    version_id INTEGER,
    ts         TEXT DEFAULT '',
    level      TEXT DEFAULT 'warn',
    message    TEXT DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_log_ver ON adjust_log(version_id);
CREATE INDEX IF NOT EXISTS idx_warn_ver ON warn_log(version_id);
"""

DEFAULT_SETTINGS = {
    "theme": "light",
    "operator": "管理员",
    "show_teacher": "1",
    "show_room": "1",
    "show_class": "0",
    "engine_time_limit": "180",
    "export_template": json.dumps(
        {
            "title": "{name}课表",
            "subtitle": "{term}　{week_text}",
            "show_teacher": True,
            "show_room": True,
            "show_class": False,
            "footer": "智能排课系统 SmartScheduler 生成",
        },
        ensure_ascii=False,
    ),
}


class DB:
    """轻量 SQLite 封装，带线程锁（H5 预览线程会并发读）。"""

    def __init__(self, path: Path | str | None = None):
        self.path = Path(path) if path else db_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.init_schema()

    # ---------- 基础操作 ----------
    def init_schema(self) -> None:
        with self._lock:
            self.conn.executescript(SCHEMA)
            for k, v in DEFAULT_SETTINGS.items():
                self.conn.execute(
                    "INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)", (k, v)
                )
            self.conn.commit()

    def q(self, sql: str, args: Iterable[Any] = ()) -> list[dict]:
        with self._lock:
            cur = self.conn.execute(sql, tuple(args))
            return [dict(r) for r in cur.fetchall()]

    def q1(self, sql: str, args: Iterable[Any] = ()) -> dict | None:
        rows = self.q(sql, args)
        return rows[0] if rows else None

    def scalar(self, sql: str, args: Iterable[Any] = (), default: Any = 0) -> Any:
        with self._lock:
            cur = self.conn.execute(sql, tuple(args))
            row = cur.fetchone()
            if row is None or row[0] is None:
                return default
            return row[0]

    def x(self, sql: str, args: Iterable[Any] = ()) -> int:
        with self._lock:
            cur = self.conn.execute(sql, tuple(args))
            self.conn.commit()
            return cur.lastrowid

    def executemany(self, sql: str, seq: Iterable[Iterable[Any]]) -> None:
        with self._lock:
            self.conn.executemany(sql, [tuple(s) for s in seq])
            self.conn.commit()

    def insert(self, table: str, data: dict) -> int:
        cols = ", ".join(data.keys())
        marks = ", ".join("?" for _ in data)
        return self.x(f"INSERT INTO {table}({cols}) VALUES ({marks})", data.values())

    def update(self, table: str, row_id: int, data: dict) -> None:
        sets = ", ".join(f"{k}=?" for k in data)
        self.x(f"UPDATE {table} SET {sets} WHERE id=?", list(data.values()) + [row_id])

    def delete(self, table: str, row_id: int) -> None:
        self.x(f"DELETE FROM {table} WHERE id=?", (row_id,))

    # ---------- 设置 ----------
    def get_setting(self, key: str, default: str = "") -> str:
        row = self.q1("SELECT value FROM settings WHERE key=?", (key,))
        return row["value"] if row else default

    def set_setting(self, key: str, value: Any) -> None:
        self.x(
            "INSERT INTO settings(key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, str(value)),
        )

    def get_json_setting(self, key: str, default: Any = None) -> Any:
        raw = self.get_setting(key, "")
        if not raw:
            return default
        try:
            return json.loads(raw)
        except Exception:
            return default

    # ---------- 常用查询 ----------
    def current_term(self) -> dict | None:
        row = self.q1("SELECT * FROM term WHERE is_current=1 ORDER BY id DESC LIMIT 1")
        if row is None:
            row = self.q1("SELECT * FROM term ORDER BY id DESC LIMIT 1")
        return row

    def teach_periods(self, term_id: int) -> list[dict]:
        return self.q(
            "SELECT * FROM period WHERE term_id=? AND is_break=0 ORDER BY teach_index",
            (term_id,),
        )

    def all_periods(self, term_id: int) -> list[dict]:
        return self.q("SELECT * FROM period WHERE term_id=? ORDER BY seq", (term_id,))

    def versions(self, term_id: int | None = None) -> list[dict]:
        if term_id:
            return self.q(
                "SELECT * FROM schedule_version WHERE term_id=? ORDER BY id DESC", (term_id,)
            )
        return self.q("SELECT * FROM schedule_version ORDER BY id DESC")

    def published_version(self, term_id: int) -> dict | None:
        return self.q1(
            "SELECT * FROM schedule_version WHERE term_id=? AND status='published' "
            "ORDER BY id DESC LIMIT 1",
            (term_id,),
        )

    def entries(self, version_id: int) -> list[dict]:
        return self.q(
            "SELECT * FROM schedule_entry WHERE version_id=? ORDER BY day, period", (version_id,)
        )

    def log(self, version_id: int | None, action: str, old_pos: str = "", new_pos: str = "",
            reason: str = "", operator: str | None = None) -> None:
        self.insert(
            "adjust_log",
            {
                "version_id": version_id,
                "ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "operator": operator or self.get_setting("operator", "管理员"),
                "action": action,
                "old_pos": old_pos,
                "new_pos": new_pos,
                "reason": reason,
            },
        )

    def warn(self, version_id: int | None, message: str, level: str = "warn") -> None:
        self.insert(
            "warn_log",
            {
                "version_id": version_id,
                "ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "level": level,
                "message": message,
            },
        )

    # ---------- 备份 ----------
    def backup(self, tag: str = "manual") -> Path:
        target = self.path.parent / "backup"
        target.mkdir(parents=True, exist_ok=True)
        dst = target / f"scheduler_{datetime.now():%Y%m%d_%H%M%S}_{tag}.db"
        with self._lock:
            self.conn.commit()
        shutil.copy2(self.path, dst)
        return dst

    def close(self) -> None:
        with self._lock:
            try:
                self.conn.commit()
                self.conn.close()
            except Exception:
                pass


# --------------------------------------------------------------------------
# 示例数据初始化
# --------------------------------------------------------------------------
def seed_if_empty(db: DB) -> bool:
    """首次启动时写入示例数据（6 班 / 12 教师 / 9 教室），并自动生成一版示例课表。"""
    if db.scalar("SELECT COUNT(*) FROM term") > 0:
        return False

    # ---------------- 学期 ----------------
    term_id = db.insert(
        "term",
        {
            "name": "2026-2027学年 第一学期",
            "start_date": "2026-09-01",
            "end_date": "2027-01-22",
            "weeks": 20,
            "week_cycle": 1,
            "is_current": 1,
            "note": "示例学期",
        },
    )

    # ---------------- 作息 ----------------
    layout = [
        ("第一节", "08:00", "08:45", 0, 1),
        ("大课间", "08:45", "09:15", 1, 0),
        ("第二节", "09:15", "10:00", 0, 2),
        ("第三节", "10:10", "10:55", 0, 3),
        ("第四节", "11:05", "11:50", 0, 4),
        ("午休", "11:50", "14:00", 1, 0),
        ("第五节", "14:00", "14:45", 0, 5),
        ("第六节", "14:55", "15:40", 0, 6),
        ("第七节", "15:50", "16:35", 0, 7),
        ("第八节", "16:45", "17:30", 0, 8),
    ]
    for seq, (name, st, et, is_break, idx) in enumerate(layout, start=1):
        db.insert(
            "period",
            {
                "term_id": term_id,
                "seq": seq,
                "name": name,
                "start_time": st,
                "end_time": et,
                "is_break": is_break,
                "teach_index": idx,
            },
        )

    # ---------------- 年级 / 专业 ----------------
    g1 = db.insert("grade", {"name": "高一", "note": ""})
    g2 = db.insert("grade", {"name": "高二", "note": ""})
    m1 = db.insert("major", {"grade_id": g2, "name": "计算机应用", "note": "示例专业"})

    # ---------------- 教室 ----------------
    room_rows = [
        ("R101 教室", "普通", 50, "教学楼A"),
        ("R102 教室", "普通", 50, "教学楼A"),
        ("R103 教室", "普通", 50, "教学楼A"),
        ("R201 教室", "普通", 50, "教学楼B"),
        ("R202 教室", "普通", 50, "教学楼B"),
        ("R203 教室", "普通", 50, "教学楼B"),
        ("M301 多媒体教室", "多媒体", 60, "教学楼C"),
        ("C501 计算机房", "多媒体", 50, "实验楼"),
        ("P001 运动场", "操场", 300, "室外"),
        ("L401 化学实验室", "实验室", 48, "实验楼"),
    ]
    room_ids = {}
    for name, rtype, cap, building in room_rows:
        room_ids[name] = db.insert(
            "room", {"name": name, "type": rtype, "capacity": cap, "building": building, "note": ""}
        )
    home_rooms = [room_ids["R101 教室"], room_ids["R102 教室"], room_ids["R103 教室"],
                  room_ids["R201 教室"], room_ids["R202 教室"], room_ids["R203 教室"]]

    # ---------------- 教师 ----------------
    teachers = [
        ("T001", "张丽", "语文", "语文组", 6),
        ("T002", "王强", "语文", "语文组", 6),
        ("T003", "李娜", "数学", "数学组", 6),
        ("T004", "刘洋", "数学", "数学组", 6),
        ("T005", "陈静", "英语", "英语组", 6),
        ("T006", "赵敏", "英语", "英语组", 6),
        ("T007", "孙磊", "物理", "理科组", 6),
        ("T008", "周涛", "化学", "理科组", 6),
        ("T009", "吴芳", "生物", "理科组", 6),
        ("T010", "郑凯", "体育", "综合组", 5),
        ("T011", "冯雪", "信息技术", "综合组", 5),
        ("T012", "何军", "历史", "文科组", 6),
    ]
    t = {}
    for code, name, subject, dept, maxd in teachers:
        t[code] = db.insert(
            "teacher",
            {"code": code, "name": name, "subject": subject, "dept": dept,
             "max_per_day": maxd, "note": ""},
        )

    # ---------------- 班级 ----------------
    classes = [
        ("高一(1)班", g1, None, 45, t["T001"]),
        ("高一(2)班", g1, None, 46, t["T002"]),
        ("高一(3)班", g1, None, 44, t["T003"]),
        ("高二(1)班", g2, m1, 42, t["T004"]),
        ("高二(2)班", g2, m1, 45, t["T005"]),
        ("高二(3)班", g2, None, 43, t["T006"]),
    ]
    class_ids = []
    for i, (name, gid, mid, cnt, head) in enumerate(classes):
        class_ids.append(
            db.insert(
                "klass",
                {"name": name, "grade_id": gid, "major_id": mid, "student_count": cnt,
                 "head_teacher_id": head, "room_id": home_rooms[i], "note": ""},
            )
        )

    # ---------------- 课程 ----------------
    courses = [
        ("语文", "必修", 5, "", "#5B8FF9"),
        ("数学", "必修", 5, "", "#3FB984"),
        ("英语", "必修", 5, "", "#F6BD16"),
        ("物理", "必修", 3, "", "#7262FD"),
        ("化学", "必修", 2, "实验室", "#78D3F8"),
        ("生物", "必修", 2, "", "#9661BC"),
        ("体育", "必修", 2, "操场", "#F6903D"),
        ("信息技术", "必修", 1, "多媒体", "#008685"),
        ("历史", "必修", 2, "", "#E8684A"),
        ("班会", "活动", 1, "", "#9270CA"),
        ("书法选修", "选修", 1, "多媒体", "#6DC8EC"),
        ("社团活动", "活动", 1, "", "#FF9D4D"),
    ]
    c = {}
    for name, ctype, weekly, rtype, color in courses:
        c[name] = db.insert(
            "course",
            {"name": name, "type": ctype, "default_weekly": weekly, "room_type": rtype,
             "color": color, "note": ""},
        )

    # 兼容关系：课程类型 × 教室类型
    compat = {
        "必修": {"普通": 1, "多媒体": 1, "实验室": 1, "操场": 0},
        "选修": {"普通": 1, "多媒体": 1, "实验室": 0, "操场": 1},
        "活动": {"普通": 1, "多媒体": 1, "实验室": 0, "操场": 1},
    }
    for ct, row in compat.items():
        for rt, allow in row.items():
            db.insert(
                "room_course_compat",
                {"course_type": ct, "room_type": rt, "allow": allow},
            )

    # ---------------- 教学计划 ----------------
    # (课程, 周课时, [(教师, 课时)…])
    plan_template = {
        "语文": (5, "yuwen"),
        "数学": (5, "math"),
        "英语": (5, "english"),
        "物理": (3, "physics"),
        "化学": (2, "chem"),
        "生物": (2, "bio"),
        "体育": (2, "pe"),
        "信息技术": (1, "it"),
        "历史": (2, "history"),
        "班会": (1, "meeting"),
        "书法选修": (1, "art"),
        "社团活动": (1, "club"),
    }
    split = {
        # 班级下标 -> 课程 -> [(教师, 课时)]
        0: {"语文": [(t["T001"], 3), (t["T002"], 2)]},
    }
    assign = [
        {"yuwen": t["T001"], "math": t["T003"], "english": t["T005"], "physics": t["T007"],
         "chem": t["T008"], "bio": t["T009"], "pe": t["T010"], "it": t["T011"],
         "history": t["T012"], "meeting": t["T001"], "art": t["T005"], "club": t["T001"]},
        {"yuwen": t["T002"], "math": t["T004"], "english": t["T006"], "physics": t["T007"],
         "chem": t["T008"], "bio": t["T009"], "pe": t["T010"], "it": t["T011"],
         "history": t["T012"], "meeting": t["T002"], "art": t["T006"], "club": t["T002"]},
        {"yuwen": t["T001"], "math": t["T003"], "english": t["T005"], "physics": t["T007"],
         "chem": t["T008"], "bio": t["T009"], "pe": t["T010"], "it": t["T011"],
         "history": t["T012"], "meeting": t["T003"], "art": t["T005"], "club": t["T003"]},
        {"yuwen": t["T002"], "math": t["T004"], "english": t["T006"], "physics": t["T007"],
         "chem": t["T008"], "bio": t["T009"], "pe": t["T010"], "it": t["T011"],
         "history": t["T012"], "meeting": t["T004"], "art": t["T006"], "club": t["T004"]},
        {"yuwen": t["T001"], "math": t["T003"], "english": t["T005"], "physics": t["T007"],
         "chem": t["T008"], "bio": t["T009"], "pe": t["T010"], "it": t["T011"],
         "history": t["T012"], "meeting": t["T005"], "art": t["T005"], "club": t["T005"]},
        {"yuwen": t["T002"], "math": t["T004"], "english": t["T006"], "physics": t["T007"],
         "chem": t["T008"], "bio": t["T009"], "pe": t["T010"], "it": t["T011"],
         "history": t["T012"], "meeting": t["T006"], "art": t["T006"], "club": t["T006"]},
    ]

    plans_by_class: dict[int, dict[str, int]] = {}
    for ci, cid in enumerate(class_ids):
        plans_by_class[cid] = {}
        for cname, (weekly, key) in plan_template.items():
            pid = db.insert(
                "teaching_plan",
                {"term_id": term_id, "class_id": cid, "course_id": c[cname],
                 "weekly_hours": weekly, "note": ""},
            )
            plans_by_class[cid][cname] = pid
            pairs = split.get(ci, {}).get(cname) or [(assign[ci][key], weekly)]
            for tid, hours in pairs:
                db.insert(
                    "plan_teacher",
                    {"plan_id": pid, "teacher_id": tid, "hours": hours},
                )

    # 走班教学班示例
    tc_id = db.insert(
        "teaching_class",
        {"name": "书法选修A班", "course_id": c["书法选修"], "teacher_id": t["T005"],
         "room_id": room_ids["M301 多媒体教室"], "note": "走班教学班示例"},
    )

    # ---------------- 学生（每班 6 名示例学生） ----------------
    surnames = "赵钱孙李周吴郑王冯陈褚卫蒋沈韩杨"
    for i, cid in enumerate(class_ids):
        for k in range(6):
            db.insert(
                "student",
                {"sno": f"2026{i + 1:02d}{k + 1:02d}", "name": f"{surnames[(i * 6 + k) % 16]}同学{k + 1}",
                 "gender": "男" if k % 2 == 0 else "女", "class_id": cid,
                 "teaching_class_id": tc_id if i == 3 and k < 3 else None, "note": ""},
            )

    # ---------------- 禁排规则 ----------------
    db.insert("rule_unavail", {"scope": "course", "ref_id": c["体育"], "day": None, "period": 1,
                               "reason": "体育课不排上午第一节"})
    db.insert("rule_unavail", {"scope": "course", "ref_id": c["体育"], "day": None, "period": 8,
                               "reason": "体育课不排第八节"})
    db.insert("rule_unavail", {"scope": "teacher", "ref_id": t["T001"], "day": 5, "period": None,
                               "reason": "周五下午教研活动"})
    db.insert("rule_unavail", {"scope": "teacher", "ref_id": t["T010"], "day": 3, "period": None,
                               "reason": "周三全天外出培训"})
    db.insert("rule_unavail", {"scope": "class", "ref_id": class_ids[0], "day": 3, "period": 8,
                               "reason": "班级例会"})
    db.insert("rule_unavail", {"scope": "room", "ref_id": room_ids["P001 运动场"], "day": 1,
                               "period": 1, "reason": "周一升旗仪式"})

    # ---------------- 预排 / 固定课 ----------------
    heads = [t["T001"], t["T002"], t["T003"], t["T004"], t["T005"], t["T006"]]
    for i, cid in enumerate(class_ids):
        db.insert(
            "preassign",
            {"term_id": term_id, "class_id": cid, "course_id": c["班会"], "teacher_id": heads[i],
             "room_id": home_rooms[i], "day": 1, "period": 1, "note": "班会固定周一第一节"},
        )
    # 高一(1)班信息技术固定周二第五节
    db.insert(
        "preassign",
        {"term_id": term_id, "class_id": class_ids[0], "course_id": c["信息技术"],
         "teacher_id": t["T011"], "room_id": room_ids["C501 计算机房"], "day": 2, "period": 5,
         "note": "机房固定时段"},
    )

    # ---------------- 连堂 / 互斥 / 偏好 ----------------
    db.insert("rule_double", {"plan_id": plans_by_class[class_ids[0]]["物理"], "length": 2})
    db.insert("rule_double", {"plan_id": plans_by_class[class_ids[3]]["化学"], "length": 2})
    db.insert("rule_mutex_teacher", {"teacher_a": t["T007"], "teacher_b": t["T008"],
                                     "note": "理科组集体备课，不得同节"})
    db.insert("rule_mutex_course", {"course_a": c["体育"], "course_b": c["信息技术"],
                                    "class_id": None, "note": "同班不排同一天"})
    for cid in class_ids:
        db.insert("rule_pref", {"class_id": cid, "max_per_day": 7, "even_spread": 1})

    # ---------------- 自动生成一版示例课表 ----------------
    try:
        from .engine import EngineOptions, ScheduleEngine
        from .domain import DataSnapshot

        snap = DataSnapshot(db, term_id)
        engine = ScheduleEngine(snap, EngineOptions(time_limit=60, optimize_rounds=800))
        result = engine.run()
        vid = db.insert(
            "schedule_version",
            {
                "term_id": term_id,
                "name": "示例课表 v1.0",
                "status": "draft",
                "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "soft_score": result.soft_score,
                "report": json.dumps(result.to_report(), ensure_ascii=False),
                "note": "首次启动自动生成",
            },
        )
        rows = [
            (vid, e.day, e.period, e.class_id, e.course_id, e.teacher_id, e.room_id, e.plan_id,
             e.week_parity, 1 if e.preassigned else 0, 0)
            for e in result.entries
        ]
        db.executemany(
            "INSERT INTO schedule_entry(version_id, day, period, class_id, course_id, teacher_id,"
            " room_id, plan_id, week_parity, locked, strong) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            rows,
        )
        db.log(vid, "自动排课", reason="首次启动生成示例课表")
    except Exception as exc:  # pragma: no cover
        import logging

        logging.getLogger(__name__).warning("示例课表生成失败：%s", exc)
        db.insert(
            "schedule_version",
            {
                "term_id": term_id,
                "name": "空白版本 v1.0",
                "status": "draft",
                "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "note": "示例课表生成失败，可手动执行自动排课",
            },
        )
    return True
