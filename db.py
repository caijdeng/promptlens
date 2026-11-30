"""数据库：用户、积分、验证码、使用记录。用的是 Python 自带的 SQLite，数据存在 data/site.db。"""
import os
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id          INTEGER PRIMARY KEY,
    email       TEXT UNIQUE NOT NULL,
    pw_hash     TEXT NOT NULL,
    credits     INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL,
    reg_ip      TEXT
);
CREATE TABLE IF NOT EXISTS email_codes (
    email       TEXT NOT NULL,
    purpose     TEXT NOT NULL,
    code_hash   TEXT NOT NULL,
    expires     REAL NOT NULL,
    tries       INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (email, purpose)
);
CREATE TABLE IF NOT EXISTS credit_log (
    id          INTEGER PRIMARY KEY,
    user_id     INTEGER NOT NULL,
    change      INTEGER NOT NULL,
    reason      TEXT NOT NULL,
    at          TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS usage (
    id          INTEGER PRIMARY KEY,
    user_id     INTEGER NOT NULL,
    at          TEXT NOT NULL,
    ok          INTEGER NOT NULL,
    tokens      INTEGER,
    seconds     REAL
);
CREATE TABLE IF NOT EXISTS events (
    kind        TEXT NOT NULL,
    key         TEXT NOT NULL,
    at          REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events ON events (kind, key, at);
CREATE TABLE IF NOT EXISTS codes (
    code        TEXT PRIMARY KEY,
    credits     INTEGER NOT NULL,
    batch       TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    used_by     INTEGER,
    used_at     TEXT
);
CREATE TABLE IF NOT EXISTS images (
    id          INTEGER PRIMARY KEY,
    user_id     INTEGER NOT NULL,
    file        TEXT NOT NULL,
    prompt      TEXT NOT NULL,
    size        TEXT NOT NULL,
    at          TEXT NOT NULL
);
"""


def db_path() -> Path:
    return Path(os.environ.get("DB_PATH") or BASE / "data" / "site.db")


def now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


@contextmanager
def conn():
    p = db_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(p, timeout=10)
    c.row_factory = sqlite3.Row
    try:
        yield c
        c.commit()
    finally:
        c.close()


def init() -> None:
    with conn() as c:
        c.executescript(SCHEMA)


# ---------- 防刷计数 ----------

def count_events(kind: str, key: str, within_seconds: float) -> int:
    with conn() as c:
        row = c.execute(
            "SELECT COUNT(*) FROM events WHERE kind=? AND key=? AND at>?",
            (kind, key, time.time() - within_seconds),
        ).fetchone()
    return row[0]


def add_event(kind: str, key: str) -> None:
    with conn() as c:
        c.execute("INSERT INTO events (kind, key, at) VALUES (?,?,?)", (kind, key, time.time()))
        # 顺手清掉两天前的旧记录
        c.execute("DELETE FROM events WHERE at<?", (time.time() - 2 * 86400,))


# ---------- 用户 ----------

def get_user_by_email(email: str):
    with conn() as c:
        return c.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()


def get_user(uid: int):
    with conn() as c:
        return c.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()


def create_user(email: str, pw_hash: str, credits: int, ip: str) -> int:
    with conn() as c:
        cur = c.execute(
            "INSERT INTO users (email, pw_hash, credits, created_at, reg_ip) VALUES (?,?,?,?,?)",
            (email, pw_hash, credits, now_text(), ip),
        )
        uid = cur.lastrowid
        c.execute(
            "INSERT INTO credit_log (user_id, change, reason, at) VALUES (?,?,?,?)",
            (uid, credits, "注册赠送", now_text()),
        )
    return uid


def set_password(email: str, pw_hash: str) -> None:
    with conn() as c:
        c.execute("UPDATE users SET pw_hash=? WHERE email=?", (pw_hash, email))


def change_credits(uid: int, change: int, reason: str) -> bool:
    """加减积分。扣分时余额不够就返回 False，不会扣成负数。"""
    with conn() as c:
        if change < 0:
            cur = c.execute(
                "UPDATE users SET credits=credits+? WHERE id=? AND credits>=?",
                (change, uid, -change),
            )
        else:
            cur = c.execute("UPDATE users SET credits=credits+? WHERE id=?", (change, uid))
        if cur.rowcount == 0:
            return False
        c.execute(
            "INSERT INTO credit_log (user_id, change, reason, at) VALUES (?,?,?,?)",
            (uid, change, reason, now_text()),
        )
    return True


def log_usage(uid: int, ok: bool, tokens, seconds) -> None:
    with conn() as c:
        c.execute(
            "INSERT INTO usage (user_id, at, ok, tokens, seconds) VALUES (?,?,?,?,?)",
            (uid, now_text(), int(ok), tokens, seconds),
        )


# ---------- 邮箱验证码 ----------

def save_code(email: str, purpose: str, code_hash: str, ttl: int) -> None:
    with conn() as c:
        c.execute(
            "INSERT OR REPLACE INTO email_codes (email, purpose, code_hash, expires, tries) VALUES (?,?,?,?,0)",
            (email, purpose, code_hash, time.time() + ttl),
        )


def check_code(email: str, purpose: str, code_hash: str, max_tries: int) -> str:
    """返回 ok / none / expired / wrong / too_many。对了就作废，防止重复使用。"""
    with conn() as c:
        row = c.execute(
            "SELECT * FROM email_codes WHERE email=? AND purpose=?", (email, purpose)
        ).fetchone()
        if not row:
            return "none"
        if row["expires"] < time.time():
            c.execute("DELETE FROM email_codes WHERE email=? AND purpose=?", (email, purpose))
            return "expired"
        if row["tries"] >= max_tries:
            return "too_many"
        if row["code_hash"] != code_hash:
            c.execute(
                "UPDATE email_codes SET tries=tries+1 WHERE email=? AND purpose=?", (email, purpose)
            )
            return "wrong"
        c.execute("DELETE FROM email_codes WHERE email=? AND purpose=?", (email, purpose))
        return "ok"


# ---------- 充值码 ----------

def add_codes(codes, credits: int, batch: str) -> None:
    with conn() as c:
        c.executemany(
            "INSERT INTO codes (code, credits, batch, created_at) VALUES (?,?,?,?)",
            [(k, credits, batch, now_text()) for k in codes],
        )


def redeem_code(code: str, uid: int):
    """用掉一个充值码。返回加了几次；码不存在返回 None；已用过返回 0。"""
    with conn() as c:
        row = c.execute("SELECT * FROM codes WHERE code=?", (code,)).fetchone()
        if not row:
            return None
        cur = c.execute(
            "UPDATE codes SET used_by=?, used_at=? WHERE code=? AND used_by IS NULL",
            (uid, now_text(), code),
        )
        if cur.rowcount == 0:
            return 0
        c.execute("UPDATE users SET credits=credits+? WHERE id=?", (row["credits"], uid))
        c.execute(
            "INSERT INTO credit_log (user_id, change, reason, at) VALUES (?,?,?,?)",
            (uid, row["credits"], f"充值码 {code[:4]}****", now_text()),
        )
        return row["credits"]


# ---------- 生成的图片 ----------

def add_image(uid: int, file: str, prompt: str, size: str) -> None:
    with conn() as c:
        c.execute(
            "INSERT INTO images (user_id, file, prompt, size, at) VALUES (?,?,?,?,?)",
            (uid, file, prompt, size, now_text()),
        )


def image_owner(file: str):
    with conn() as c:
        row = c.execute("SELECT user_id FROM images WHERE file=?", (file,)).fetchone()
    return row["user_id"] if row else None
