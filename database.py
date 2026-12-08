"""SQLite storage: people, face embeddings, attendance sessions and alerts."""
import sqlite3
from contextlib import contextmanager
from datetime import datetime

import numpy as np

class Duplicate(Exception):
    """The ID or e-mail is already taken."""


SESSIONS_TABLE = """
CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY,
    started_at TEXT NOT NULL,
    ended_at TEXT
)"""

ATTENDANCE_TABLE = """
CREATE TABLE IF NOT EXISTS attendance (
    id INTEGER PRIMARY KEY,
    session_id INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    person_id INTEGER NOT NULL REFERENCES people(id) ON DELETE CASCADE,
    first_seen TEXT NOT NULL,
    last_seen TEXT NOT NULL,
    score REAL NOT NULL,
    UNIQUE (session_id, person_id)
)"""

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS people (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    code TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS embeddings (
    id INTEGER PRIMARY KEY,
    person_id INTEGER NOT NULL REFERENCES people(id) ON DELETE CASCADE,
    vector BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY,
    created_at TEXT NOT NULL,
    kind TEXT NOT NULL,
    person_id INTEGER REFERENCES people(id) ON DELETE CASCADE,
    image BLOB NOT NULL
);
""" + SESSIONS_TABLE + ";" + ATTENDANCE_TABLE + ";"


def stamp(when=None):
    return (when or datetime.now()).strftime("%Y-%m-%d %H:%M:%S")


class Database:
    def __init__(self, path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        self._upgrade_daily_attendance()
        with self._connect() as db:
            db.executescript(SCHEMA)

    @contextmanager
    def _connect(self):
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("PRAGMA secure_delete = ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    def _upgrade_daily_attendance(self):
        """The first version kept one row per day. Turn each day into a session."""
        with self._connect() as db:
            columns = [r["name"] for r in db.execute("PRAGMA table_info(attendance)")]
            if "day" not in columns:
                return
            db.execute("BEGIN")       # all or nothing
            db.execute("ALTER TABLE attendance RENAME TO attendance_old")
            db.execute(SESSIONS_TABLE)
            db.execute(ATTENDANCE_TABLE)
            today = stamp()[:10]
            days = db.execute(
                "SELECT day, MIN(first_seen) AS first, MAX(last_seen) AS last "
                "FROM attendance_old GROUP BY day ORDER BY day").fetchall()
            for d in days:
                # Today's session stays open so the live list does not empty.
                ended = None if d["day"] == today else f"{d['day']} {d['last']}"
                session_id = db.execute(
                    "INSERT INTO sessions (started_at, ended_at) VALUES (?, ?)",
                    (f"{d['day']} {d['first']}", ended)).lastrowid
                db.execute(
                    "INSERT INTO attendance (session_id, person_id, first_seen, last_seen, score) "
                    "SELECT ?, person_id, first_seen, last_seen, score "
                    "FROM attendance_old WHERE day = ?", (session_id, d["day"]))
            db.execute("DROP TABLE attendance_old")

    # Accounts

    def add_user(self, email, password_hash, role):
        with self._connect() as db:
            try:
                return db.execute(
                    "INSERT INTO users (email, password_hash, role) VALUES (?, ?, ?)",
                    (email, password_hash, role)).lastrowid
            except sqlite3.IntegrityError:
                raise Duplicate()

    def user_by_email(self, email):
        with self._connect() as db:
            return db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()

    def user_by_id(self, user_id):
        with self._connect() as db:
            return db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()

    def users(self):
        with self._connect() as db:
            return db.execute("SELECT * FROM users ORDER BY email").fetchall()

    def delete_user(self, user_id):
        with self._connect() as db:
            return db.execute("DELETE FROM users WHERE id = ?", (user_id,)).rowcount > 0

    # People

    def add_person(self, name, code, vectors):
        """Raises Duplicate if the code is already used."""
        with self._connect() as db:
            try:
                person_id = db.execute(
                    "INSERT INTO people (name, code, created_at) VALUES (?, ?, ?)",
                    (name, code, stamp()),
                ).lastrowid
            except sqlite3.IntegrityError:
                raise Duplicate()
            db.executemany(
                "INSERT INTO embeddings (person_id, vector) VALUES (?, ?)",
                [(person_id, np.asarray(v, np.float32).tobytes()) for v in vectors],
            )
        return person_id

    def delete_person(self, person_id):
        with self._connect() as db:
            return db.execute("DELETE FROM people WHERE id = ?", (person_id,)).rowcount > 0

    def people(self):
        with self._connect() as db:
            return db.execute(
                "SELECT p.id, p.name, p.code, p.created_at, COUNT(e.id) AS photos "
                "FROM people p LEFT JOIN embeddings e ON e.person_id = p.id "
                "GROUP BY p.id ORDER BY p.name"
            ).fetchall()

    def best_match(self, vector):
        """Closest stored face as (person_id, name, similarity), or None if empty."""
        with self._connect() as db:
            rows = db.execute(
                "SELECT p.id, p.name, e.vector FROM embeddings e "
                "JOIN people p ON p.id = e.person_id"
            ).fetchall()
        if not rows:
            return None
        known = np.stack([np.frombuffer(r["vector"], np.float32) for r in rows])
        scores = known @ np.asarray(vector, np.float32)
        best = int(np.argmax(scores))
        return rows[best]["id"], rows[best]["name"], float(scores[best])

    # Attendance sessions

    def open_session(self):
        with self._connect() as db:
            return db.execute(
                "SELECT * FROM sessions WHERE ended_at IS NULL ORDER BY id DESC").fetchone()

    def start_session(self, when=None):
        """Keeps the current session if one is already open."""
        current = self.open_session()
        if current:
            return current["id"]
        with self._connect() as db:
            return db.execute(
                "INSERT INTO sessions (started_at) VALUES (?)", (stamp(when),)).lastrowid

    def finish_session(self, when=None):
        """Close the open session. A session where nobody was seen is dropped."""
        with self._connect() as db:
            db.execute("UPDATE sessions SET ended_at = ? WHERE ended_at IS NULL", (stamp(when),))
            db.execute(
                "DELETE FROM sessions WHERE ended_at IS NOT NULL "
                "AND id NOT IN (SELECT session_id FROM attendance)")

    def mark_present(self, person_id, score, when=None):
        """True if newly marked, False if already marked, None if no session is open."""
        current = self.open_session()
        if not current:
            return None
        time = stamp(when)[11:]
        with self._connect() as db:
            new = db.execute(
                "INSERT OR IGNORE INTO attendance "
                "(session_id, person_id, first_seen, last_seen, score) VALUES (?, ?, ?, ?, ?)",
                (current["id"], person_id, time, time, score),
            ).rowcount > 0
            if not new:
                db.execute(
                    "UPDATE attendance SET last_seen = ?, score = MAX(score, ?) "
                    "WHERE session_id = ? AND person_id = ?",
                    (time, score, current["id"], person_id),
                )
        return new

    def session_rows(self, session_id):
        with self._connect() as db:
            return db.execute(
                "SELECT p.code, p.name, a.first_seen, a.last_seen, a.score "
                "FROM attendance a JOIN people p ON p.id = a.person_id "
                "WHERE a.session_id = ? ORDER BY a.first_seen",
                (session_id,),
            ).fetchall()

    def sessions_on(self, day):
        with self._connect() as db:
            return db.execute(
                "SELECT * FROM sessions WHERE substr(started_at, 1, 10) = ? ORDER BY started_at",
                (day,),
            ).fetchall()

    # Alerts

    def add_alert(self, kind, image, person_id=None, keep=200, when=None):
        with self._connect() as db:
            db.execute(
                "INSERT INTO alerts (created_at, kind, person_id, image) VALUES (?, ?, ?, ?)",
                (stamp(when), kind, person_id, image))
            db.execute(
                "DELETE FROM alerts WHERE id NOT IN "
                "(SELECT id FROM alerts ORDER BY id DESC LIMIT ?)", (keep,))

    def alerts(self):
        with self._connect() as db:
            return db.execute(
                "SELECT a.id, a.created_at, a.kind, p.name FROM alerts a "
                "LEFT JOIN people p ON p.id = a.person_id ORDER BY a.id DESC").fetchall()

    def alert_image(self, alert_id):
        with self._connect() as db:
            row = db.execute("SELECT image FROM alerts WHERE id = ?", (alert_id,)).fetchone()
        return row["image"] if row else None

    def alerts_on(self, day):
        with self._connect() as db:
            return db.execute(
                "SELECT COUNT(*) FROM alerts WHERE substr(created_at, 1, 10) = ?",
                (day,)).fetchone()[0]

    def delete_alerts(self, alert_id=None):
        with self._connect() as db:
            if alert_id is None:
                return db.execute("DELETE FROM alerts").rowcount
            return db.execute("DELETE FROM alerts WHERE id = ?", (alert_id,)).rowcount
