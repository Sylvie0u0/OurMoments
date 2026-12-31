"""SQLite：动态、点赞、评论、排队要做的事、key/value。"""
from __future__ import annotations

import sqlite3
import threading
from datetime import datetime, timezone

from . import config

lock = threading.RLock()
_conn: sqlite3.Connection | None = None

SCHEMA = """
CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS moments (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    author      TEXT NOT NULL,                -- 'her' | 'him' | 设定里的人名
    content     TEXT NOT NULL DEFAULT '',
    note        TEXT,                         -- 他发的：心里的备注（她看不到）
    images      TEXT NOT NULL DEFAULT '[]',
    photo       TEXT,                         -- 别人发的、没真画图时：照片拍的是什么（文字）
    image_desc  TEXT,                         -- 她的图：他第一次看时写的描述，以后看这条用它
    created_at  TEXT NOT NULL,
    deleted     INTEGER NOT NULL DEFAULT 0,
    him_seen    INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS likes (
    moment_id   INTEGER NOT NULL,
    who         TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    PRIMARY KEY (moment_id, who)
);
CREATE TABLE IF NOT EXISTS comments (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    moment_id   INTEGER NOT NULL,
    author      TEXT NOT NULL,
    content     TEXT NOT NULL,
    reply_to    INTEGER,
    created_at  TEXT NOT NULL,
    deleted     INTEGER NOT NULL DEFAULT 0,
    him_seen    INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS jobs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    kind        TEXT NOT NULL,
    due_at      TEXT NOT NULL,
    payload     TEXT NOT NULL DEFAULT '{}',
    status      TEXT NOT NULL DEFAULT 'todo',  -- todo | running | done
    created_at  TEXT NOT NULL
);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def conn() -> sqlite3.Connection:
    global _conn
    if _conn is None:
        config.DATA.mkdir(parents=True, exist_ok=True)
        _conn = sqlite3.connect(config.DB_PATH, check_same_thread=False)
        _conn.row_factory = sqlite3.Row
        _conn.execute("PRAGMA journal_mode=WAL")
    return _conn


def init() -> None:
    with lock:
        conn().executescript(SCHEMA)
        conn().commit()


def q(sql: str, args=()) -> list[dict]:
    with lock:
        return [dict(r) for r in conn().execute(sql, args).fetchall()]


def x(sql: str, args=()) -> int:
    with lock:
        cur = conn().execute(sql, args)
        conn().commit()
        return cur.lastrowid


def get_kv(key: str, default: str | None = None) -> str | None:
    r = q("SELECT value FROM kv WHERE key = ?", (key,))
    return r[0]["value"] if r else default


def set_kv(key: str, value: str) -> None:
    x("INSERT INTO kv VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, value))


def wipe() -> None:
    with lock:
        for t in ("moments", "likes", "comments", "jobs", "kv"):
            conn().execute(f"DELETE FROM {t}")
        conn().commit()
