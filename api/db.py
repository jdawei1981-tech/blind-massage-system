"""SQLite database initialization and connection helpers."""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

DEFAULT_DB_PATH = os.environ.get("DB_PATH", "data/shop.db")

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;

CREATE TABLE IF NOT EXISTS services (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    duration_minutes INTEGER NOT NULL CHECK (duration_minutes > 0),
    price REAL NOT NULL CHECK (price >= 0),
    commission_rate REAL NOT NULL DEFAULT 0.4 CHECK (commission_rate >= 0 AND commission_rate <= 1),
    description TEXT NOT NULL DEFAULT '',
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS therapists (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    phone TEXT NOT NULL DEFAULT '',
    specialty TEXT NOT NULL DEFAULT '全身推拿',
    status TEXT NOT NULL DEFAULT 'available' CHECK (status IN ('available', 'busy', 'off_duty')),
    queue_order INTEGER NOT NULL DEFAULT 1,
    voice_enabled INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS rooms (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL DEFAULT 'available' CHECK (status IN ('available', 'occupied', 'cleaning'))
);

CREATE TABLE IF NOT EXISTS appointments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_name TEXT NOT NULL,
    customer_phone TEXT NOT NULL,
    service_id INTEGER NOT NULL REFERENCES services(id),
    therapist_id INTEGER REFERENCES therapists(id),
    scheduled_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'confirmed', 'checked_in', 'cancelled')),
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    appointment_id INTEGER REFERENCES appointments(id),
    customer_name TEXT NOT NULL DEFAULT '散客',
    service_id INTEGER NOT NULL REFERENCES services(id),
    therapist_id INTEGER NOT NULL REFERENCES therapists(id),
    room_id INTEGER NOT NULL REFERENCES rooms(id),
    status TEXT NOT NULL DEFAULT 'in_progress' CHECK (status IN ('in_progress', 'completed', 'paid', 'cancelled')),
    extra_minutes INTEGER NOT NULL DEFAULT 0 CHECK (extra_minutes >= 0),
    total_amount REAL NOT NULL DEFAULT 0 CHECK (total_amount >= 0),
    commission_amount REAL NOT NULL DEFAULT 0 CHECK (commission_amount >= 0),
    payment_method TEXT DEFAULT NULL CHECK (payment_method IS NULL OR payment_method IN ('wechat', 'alipay', 'cash', 'member_card')),
    notes TEXT NOT NULL DEFAULT '',
    started_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    ended_at TEXT DEFAULT NULL,
    paid_at TEXT DEFAULT NULL
);

CREATE TABLE IF NOT EXISTS ledger_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    entry_type TEXT NOT NULL CHECK (entry_type IN ('income', 'expense')),
    category TEXT NOT NULL,
    amount REAL NOT NULL CHECK (amount >= 0),
    payment_method TEXT NOT NULL DEFAULT 'cash',
    order_id INTEGER REFERENCES orders(id),
    note TEXT NOT NULL DEFAULT '',
    recorded_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
"""


def get_connection(db_path: str | None = None) -> sqlite3.Connection:
    path = db_path or DEFAULT_DB_PATH
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db(db_path: str | None = None, seed: bool = True) -> None:
    conn = get_connection(db_path)
    try:
        conn.executescript(SCHEMA_SQL)
        if seed:
            _seed_defaults(conn)
        conn.commit()
    finally:
        conn.close()


def _seed_defaults(conn: sqlite3.Connection) -> None:
    service_count = conn.execute("SELECT COUNT(*) FROM services").fetchone()[0]
    if service_count == 0:
        conn.executemany(
            """
            INSERT INTO services (name, duration_minutes, price, commission_rate, description)
            VALUES (?, ?, ?, ?, ?)
            """,
            [
                ("盲人全身推拿", 60, 88.0, 0.40, "经典全身经络推拿，缓解疲劳"),
                ("肩颈腰背调理", 45, 68.0, 0.40, "针对久坐肩颈僵硬、腰背酸痛"),
                ("足底反射推拿", 60, 78.0, 0.40, "足部穴位按摩加小腿放松"),
                ("刮痧拔罐理疗", 30, 48.0, 0.35, "祛湿散寒、疏通经络"),
            ],
        )

    therapist_count = conn.execute("SELECT COUNT(*) FROM therapists").fetchone()[0]
    if therapist_count == 0:
        conn.executemany(
            """
            INSERT INTO therapists (name, phone, specialty, status, queue_order, voice_enabled)
            VALUES (?, ?, ?, 'available', ?, 1)
            """,
            [
                ("王师傅", "13800001001", "全身推拿 / 正骨调理", 1),
                ("李师傅", "13800001002", "肩颈调理 / 足疗", 2),
                ("张师傅", "13800001003", "经络推拿 / 刮痧拔罐", 3),
            ],
        )

    room_count = conn.execute("SELECT COUNT(*) FROM rooms").fetchone()[0]
    if room_count == 0:
        conn.executemany(
            "INSERT INTO rooms (name, status) VALUES (?, 'available')",
            [
                ("101包间-1号床",),
                ("101包间-2号床",),
                ("102单人间",),
                ("大厅理疗床-1",),
            ],
        )
