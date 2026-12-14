"""Shared helpers: paths, secrets, database. Python standard library only (no installs)."""
import json
import os
import sqlite3
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"
DATA_DIR = ROOT / "data"
DB_PATH = DATA_DIR / "job_agent.db"


def load_profile():
    with open(CONFIG_DIR / "profile.json", encoding="utf-8") as f:
        return json.load(f)


def load_secrets():
    """Read config/secrets.env (KEY=VALUE lines). Real environment variables win."""
    secrets = {}
    path = CONFIG_DIR / "secrets.env"
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                secrets[k.strip()] = v.strip()
    for k in list(secrets) + ["ADZUNA_APP_ID", "ADZUNA_APP_KEY"]:
        if os.environ.get(k):
            secrets[k] = os.environ[k]
    return secrets


def db():
    DATA_DIR.mkdir(exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS seen_jobs (
            job_id TEXT PRIMARY KEY,
            title TEXT, company TEXT, location TEXT, url TEXT,
            score INTEGER, first_seen TEXT DEFAULT (date('now','localtime'))
        );
        CREATE TABLE IF NOT EXISTS applications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            company TEXT NOT NULL, role TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'Applied',
            source TEXT, url TEXT, notes TEXT,
            applied_on TEXT DEFAULT (date('now','localtime')),
            updated_on TEXT DEFAULT (date('now','localtime'))
        );
        CREATE TABLE IF NOT EXISTS interview_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            company TEXT, round TEXT, questions TEXT,
            went_well TEXT, to_improve TEXT,
            logged_on TEXT DEFAULT (date('now','localtime'))
        );
        """
    )
    return conn
