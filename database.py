"""SQLite helpers for the Smart Home Energy Monitoring & Cost Analysis System.

Every record, tariff slab and setting belongs to a user (multi-user, private data).
"""
import os
import sqlite3
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DB = os.path.join(BASE_DIR, "instance", "energy.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    username        TEXT NOT NULL UNIQUE COLLATE NOCASE,
    name            TEXT NOT NULL,
    password_hash   TEXT NOT NULL,
    created_at      TEXT NOT NULL,
    failed_attempts INTEGER NOT NULL DEFAULT 0,
    locked_until    TEXT
);

CREATE TABLE IF NOT EXISTS records (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id       INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    month         TEXT NOT NULL,                 -- 'YYYY-MM'
    entry_mode    TEXT NOT NULL,                 -- 'METER' or 'DIRECT'
    prev_reading  REAL,
    curr_reading  REAL,
    units         REAL NOT NULL CHECK (units >= 0),
    notes         TEXT DEFAULT '',
    created_at    TEXT NOT NULL,
    UNIQUE (user_id, month)
);

CREATE TABLE IF NOT EXISTS tariff_slabs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    slab_order  INTEGER NOT NULL,
    lower_unit  REAL NOT NULL,
    upper_unit  REAL,                            -- NULL = no upper limit
    rate        REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    key     TEXT NOT NULL,
    value   TEXT NOT NULL,
    PRIMARY KEY (user_id, key)
);
"""

# Sample residential tariff (editable from the Tariff page).
DEFAULT_SLABS = [(0, 100, 4.71), (100, 300, 10.29), (300, 500, 14.55), (500, None, 16.64)]
DEFAULT_SETTINGS = {"fixed_charge": "128", "duty_percent": "16", "threshold_percent": "25"}

MAX_FAILED = 5          # wrong passwords before a temporary lock
LOCK_MINUTES = 5


def connect(path=None):
    path = path or DEFAULT_DB
    os.makedirs(os.path.dirname(path), exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _columns(conn, table):
    return [r["name"] for r in conn.execute(f"PRAGMA table_info({table})")]


def init_db(conn):
    """Create tables.  A database from the single-user version is kept as *_legacy tables
    and handed to the first account that registers (see claim_legacy)."""
    for t in ("records", "tariff_slabs", "settings"):
        cols = _columns(conn, t)
        if cols and "user_id" not in cols:
            conn.execute(f"DROP TABLE IF EXISTS {t}_legacy")
            conn.execute(f"ALTER TABLE {t} RENAME TO {t}_legacy")
    conn.executescript(SCHEMA)
    conn.commit()


# ---- users ----------------------------------------------------------------
def create_user(conn, username, name, password_hash):
    cur = conn.execute("INSERT INTO users(username, name, password_hash, created_at) VALUES (?,?,?,?)",
                       (username, name, password_hash, datetime.now().isoformat(timespec="seconds")))
    uid = cur.lastrowid
    save_slabs(conn, uid, DEFAULT_SLABS)
    for k, v in DEFAULT_SETTINGS.items():
        conn.execute("INSERT OR IGNORE INTO settings(user_id, key, value) VALUES (?,?,?)", (uid, k, v))
    conn.commit()
    return uid


def user_count(conn):
    return conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]


def get_user(conn, uid):
    r = conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
    return dict(r) if r else None


def get_user_by_username(conn, username):
    r = conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
    return dict(r) if r else None


def record_failed_login(conn, uid):
    """Count a wrong password; lock the account briefly after MAX_FAILED tries."""
    u = get_user(conn, uid)
    n = u["failed_attempts"] + 1
    locked = None
    if n >= MAX_FAILED:
        from datetime import timedelta
        locked = (datetime.now() + timedelta(minutes=LOCK_MINUTES)).isoformat(timespec="seconds")
        n = 0
    conn.execute("UPDATE users SET failed_attempts=?, locked_until=? WHERE id=?", (n, locked, uid))
    conn.commit()
    return locked


def reset_failures(conn, uid):
    conn.execute("UPDATE users SET failed_attempts=0, locked_until=NULL WHERE id=?", (uid,))
    conn.commit()


def claim_legacy(conn, uid):
    """Give data from the pre-login version to this (first) user.  Returns rows adopted."""
    names = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if "records_legacy" not in names:
        return 0
    n = conn.execute("INSERT INTO records(user_id, month, entry_mode, prev_reading, curr_reading, units, notes, created_at) "
                     "SELECT ?, month, entry_mode, prev_reading, curr_reading, units, notes, created_at FROM records_legacy",
                     (uid,)).rowcount
    if "tariff_slabs_legacy" in names and conn.execute("SELECT COUNT(*) FROM tariff_slabs_legacy").fetchone()[0]:
        conn.execute("DELETE FROM tariff_slabs WHERE user_id=?", (uid,))
        conn.execute("INSERT INTO tariff_slabs(user_id, slab_order, lower_unit, upper_unit, rate) "
                     "SELECT ?, slab_order, lower_unit, upper_unit, rate FROM tariff_slabs_legacy", (uid,))
    if "settings_legacy" in names:
        conn.execute("INSERT OR REPLACE INTO settings(user_id, key, value) SELECT ?, key, value FROM settings_legacy", (uid,))
    for t in ("records_legacy", "tariff_slabs_legacy", "settings_legacy"):
        conn.execute(f"DROP TABLE IF EXISTS {t}")
    conn.commit()
    return n


# ---- tariff ---------------------------------------------------------------
def get_slabs(conn, uid):
    rows = conn.execute("SELECT lower_unit, upper_unit, rate FROM tariff_slabs WHERE user_id=? ORDER BY slab_order",
                        (uid,)).fetchall()
    return [(r["lower_unit"], r["upper_unit"], r["rate"]) for r in rows]


def save_slabs(conn, uid, slabs):
    conn.execute("DELETE FROM tariff_slabs WHERE user_id=?", (uid,))
    for i, (lo, up, rate) in enumerate(slabs, start=1):
        conn.execute("INSERT INTO tariff_slabs(user_id, slab_order, lower_unit, upper_unit, rate) VALUES (?,?,?,?,?)",
                     (uid, i, lo, up, rate))
    conn.commit()


def get_settings(conn, uid):
    s = {r["key"]: float(r["value"]) for r in conn.execute("SELECT key, value FROM settings WHERE user_id=?", (uid,))}
    for k, v in DEFAULT_SETTINGS.items():
        s.setdefault(k, float(v))
    return s


def save_settings(conn, uid, **values):
    for k, v in values.items():
        conn.execute("INSERT INTO settings(user_id, key, value) VALUES (?,?,?) "
                     "ON CONFLICT(user_id, key) DO UPDATE SET value = excluded.value", (uid, k, str(v)))
    conn.commit()


# ---- records --------------------------------------------------------------
def all_records(conn, uid):
    return [dict(r) for r in conn.execute("SELECT * FROM records WHERE user_id=? ORDER BY month ASC", (uid,))]


def get_record(conn, uid, rec_id):
    r = conn.execute("SELECT * FROM records WHERE id=? AND user_id=?", (rec_id, uid)).fetchone()
    return dict(r) if r else None


def latest_record(conn, uid, before_month=None):
    if before_month:
        r = conn.execute("SELECT * FROM records WHERE user_id=? AND month < ? ORDER BY month DESC LIMIT 1",
                         (uid, before_month)).fetchone()
    else:
        r = conn.execute("SELECT * FROM records WHERE user_id=? ORDER BY month DESC LIMIT 1", (uid,)).fetchone()
    return dict(r) if r else None


def insert_record(conn, uid, month, mode, prev, curr, units, notes=""):
    conn.execute(
        "INSERT INTO records(user_id, month, entry_mode, prev_reading, curr_reading, units, notes, created_at) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (uid, month, mode, prev, curr, units, notes, datetime.now().isoformat(timespec="seconds")))
    conn.commit()


def update_record(conn, uid, rec_id, month, mode, prev, curr, units, notes=""):
    conn.execute("UPDATE records SET month=?, entry_mode=?, prev_reading=?, curr_reading=?, units=?, notes=? "
                 "WHERE id=? AND user_id=?", (month, mode, prev, curr, units, notes, rec_id, uid))
    conn.commit()


def delete_record(conn, uid, rec_id):
    conn.execute("DELETE FROM records WHERE id=? AND user_id=?", (rec_id, uid))
    conn.commit()


def month_exists(conn, uid, month, exclude_id=None):
    q, args = "SELECT id FROM records WHERE user_id=? AND month=?", [uid, month]
    if exclude_id:
        q += " AND id != ?"
        args.append(exclude_id)
    return conn.execute(q, args).fetchone() is not None
