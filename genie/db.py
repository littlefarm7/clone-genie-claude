"""Banco SQLite, caminhos e configurações do Genie Dark."""
import json
import os
import sqlite3
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FROZEN = getattr(sys, "frozen", False)


def _user_data():
    """No app instalado, os dados ficam na pasta do usuário (a pasta do programa pode ser só leitura)."""
    home = Path.home()
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA", home / "AppData" / "Roaming")) / "GenieDark"
    if sys.platform == "darwin":
        return home / "Library" / "Application Support" / "GenieDark"
    return Path(os.environ.get("XDG_DATA_HOME", home / ".local" / "share")) / "genie-dark"


DATA = Path(os.environ.get("GENIE_DATA") or (_user_data() if FROZEN else ROOT / "data"))
OUT = DATA / "output"
MUSIC = DATA / "music"
REFS = DATA / "refs"
WEB = Path(getattr(sys, "_MEIPASS", ROOT)) / "web"

_lock = threading.RLock()
_conn = None

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS channels (
  id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT, yt_channel_id TEXT,
  thumb TEXT, token_json TEXT, demo INTEGER DEFAULT 0, created_at REAL);
CREATE TABLE IF NOT EXISTS molds (
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, niche TEXT, tone TEXT,
  language TEXT DEFAULT 'pt-BR', style TEXT DEFAULT 'documentario',
  thumb_style TEXT DEFAULT 'impacto', product TEXT, voice TEXT,
  channel_id INTEGER, schedule_times TEXT DEFAULT '["12:00","18:00"]',
  format TEXT DEFAULT 'long', duration_min REAL DEFAULT 3, autopilot INTEGER DEFAULT 0,
  videos_per_day INTEGER DEFAULT 1, notes TEXT, created_at REAL);
CREATE TABLE IF NOT EXISTS hunts (
  id INTEGER PRIMARY KEY AUTOINCREMENT, niche TEXT, params TEXT, results TEXT, created_at REAL);
CREATE TABLE IF NOT EXISTS videos (
  id INTEGER PRIMARY KEY AUTOINCREMENT, mold_id INTEGER, topic TEXT, status TEXT,
  style TEXT, script TEXT, title TEXT, description TEXT, tags TEXT,
  video_path TEXT, thumb_path TEXT, srt_path TEXT, duration REAL,
  suggested_at TEXT, log TEXT DEFAULT '', created_at REAL);
CREATE TABLE IF NOT EXISTS queue (
  id INTEGER PRIMARY KEY AUTOINCREMENT, video_id INTEGER, channel_id INTEGER,
  publish_at TEXT, privacy TEXT DEFAULT 'public', status TEXT DEFAULT 'pending',
  yt_video_id TEXT, error TEXT, attempts INTEGER DEFAULT 0, created_at REAL, updated_at REAL);
CREATE TABLE IF NOT EXISTS stats (
  id INTEGER PRIMARY KEY AUTOINCREMENT, channel_id INTEGER, day TEXT,
  views INTEGER, subs INTEGER, revenue REAL, UNIQUE(channel_id, day));
CREATE TABLE IF NOT EXISTS incomes (
  id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, channel_id INTEGER,
  description TEXT, amount REAL, day TEXT, created_at REAL);
CREATE TABLE IF NOT EXISTS custom_styles (
  id INTEGER PRIMARY KEY AUTOINCREMENT, key TEXT UNIQUE, name TEXT, params TEXT,
  source TEXT, created_at REAL);
CREATE TABLE IF NOT EXISTS jobs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, status TEXT, progress REAL DEFAULT 0,
  message TEXT, result TEXT, created_at REAL, updated_at REAL);
CREATE TABLE IF NOT EXISTS agent_runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, mold_id INTEGER, day TEXT, status TEXT,
  log TEXT, created_at REAL);
"""

DEFAULTS = {
    "demo": "1",
    "anthropic_key": "",
    "claude_model": "claude-opus-5-5",
    "youtube_api_key": "",
    "google_client_id": "",
    "google_client_secret": "",
    "upload_lead_hours": "2",
    "queue_interval_min": "10",
    "autopilot_enabled": "0",
    "autopilot_hour": "06:00",
    "wizard_done": "0",
    "port": "8765",
}

SECRET_KEYS = {"anthropic_key", "youtube_api_key", "google_client_secret"}


def conn():
    global _conn
    with _lock:
        if _conn is None:
            for d in (DATA, OUT, MUSIC, REFS):
                d.mkdir(parents=True, exist_ok=True)
            _conn = sqlite3.connect(DATA / "genie.db", check_same_thread=False)
            _conn.row_factory = sqlite3.Row
            _conn.executescript(SCHEMA)
            _conn.commit()
        return _conn


def reset_for_tests(path):
    """Aponta o banco para outra pasta (usado nos testes)."""
    global _conn, DATA, OUT, MUSIC, REFS
    with _lock:
        if _conn is not None:
            _conn.close()
        _conn = None
        DATA = Path(path)
        OUT, MUSIC, REFS = DATA / "output", DATA / "music", DATA / "refs"


def q(sql, args=()):
    with _lock:
        cur = conn().execute(sql, args)
        rows = [dict(r) for r in cur.fetchall()]
        conn().commit()
        return rows


def q1(sql, args=()):
    rows = q(sql, args)
    return rows[0] if rows else None


def ex(sql, args=()):
    with _lock:
        cur = conn().execute(sql, args)
        conn().commit()
        return cur.lastrowid


def insert(table, data):
    data = {k: (json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v)
            for k, v in data.items()}
    data.setdefault("created_at", time.time())
    cols = ",".join(data)
    marks = ",".join("?" * len(data))
    return ex(f"INSERT INTO {table} ({cols}) VALUES ({marks})", tuple(data.values()))


def update(table, row_id, data):
    if not data:
        return
    data = {k: (json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v)
            for k, v in data.items()}
    sets = ",".join(f"{k}=?" for k in data)
    ex(f"UPDATE {table} SET {sets} WHERE id=?", (*data.values(), row_id))


def get(key):
    row = q1("SELECT value FROM settings WHERE key=?", (key,))
    if row is None:
        return DEFAULTS.get(key, "")
    return row["value"]


def put(key, value):
    ex("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
       (key, str(value)))


def demo():
    return get("demo") == "1"


def all_settings(mask=True):
    out = dict(DEFAULTS)
    for r in q("SELECT key,value FROM settings"):
        out[r["key"]] = r["value"]
    if mask:
        for k in SECRET_KEYS:
            v = out.get(k) or ""
            out[k] = ("•" * 6 + v[-4:]) if v else ""
            out[k + "_set"] = bool(v)
    return out


def loads(v, default=None):
    if v is None or v == "":
        return default
    try:
        return json.loads(v)
    except (TypeError, ValueError):
        return default


# ---------- jobs ----------
def job_new(kind, message=""):
    return insert("jobs", {"kind": kind, "status": "running", "message": message,
                           "updated_at": time.time()})


def job_set(job_id, **kw):
    if job_id is None:
        return
    kw["updated_at"] = time.time()
    if "result" in kw and not isinstance(kw["result"], str):
        kw["result"] = json.dumps(kw["result"], ensure_ascii=False)
    update("jobs", job_id, kw)
