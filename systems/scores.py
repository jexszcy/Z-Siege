"""The best runs on this PC, kept in a small database beside the saved game. Never sent anywhere."""

import sqlite3
import time
from contextlib import closing
from pathlib import Path

from systems.profile import path
from systems.quests import QUESTS

FIELDS = ("name", "theme", "mode", "won", "wave", "kills", "seconds", "tags", "money", "players")
# survival is about how far you got, a quest about how fast you finished it
ORDER = {False: "wave DESC, kills DESC, seconds", True: "won DESC, CASE WHEN won THEN seconds ELSE -kills END"}


def file() -> Path:
    return path().with_name("scores.db")


def _open() -> sqlite3.Connection:
    file().parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(file(), timeout=2)
    try:
        db.execute("CREATE TABLE IF NOT EXISTS runs (id INTEGER PRIMARY KEY, played TEXT, name TEXT, theme TEXT, "
                   "mode INTEGER, won INTEGER, wave INTEGER, kills INTEGER, seconds REAL, tags INTEGER, "
                   "money INTEGER, players INTEGER)")
    except sqlite3.Error:
        db.close()  # or a damaged file stays locked, and cannot be moved or deleted
        raise
    return db


def best(mode: int, limit: int = 10) -> list[dict]:
    """The top runs of a mode (systems.quests.MODES), best first. Empty if they cannot be read."""
    try:
        with closing(_open()) as db:
            db.row_factory = sqlite3.Row
            rows = db.execute(f"SELECT * FROM runs WHERE mode = ? ORDER BY {ORDER[mode in QUESTS]}, id LIMIT ?",
                              (mode, limit)).fetchall()
            return [dict(row) for row in rows]
    except (sqlite3.Error, OSError) as error:
        print(f"could not read {file()}: {error}")
        return []


def record(**run) -> bool:
    """Keep a finished run. True when it is the best of its mode on this PC."""
    try:
        with closing(_open()) as db, db:
            added = db.execute(f"INSERT INTO runs (played, {', '.join(FIELDS)}) VALUES (?{', ?' * len(FIELDS)})",
                               (time.strftime("%Y-%m-%d"), *(run[f] for f in FIELDS))).lastrowid
    except (sqlite3.Error, OSError) as error:
        print(f"could not save the run to {file()}: {error}")
        return False
    top = best(run["mode"], 1)
    return bool(top) and top[0]["id"] == added and (run["won"] or run["mode"] not in QUESTS)
