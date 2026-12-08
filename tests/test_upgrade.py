"""A database from the first version must keep its records."""
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from database import Database, stamp  # noqa: E402

OLD = """
CREATE TABLE people (id INTEGER PRIMARY KEY, name TEXT NOT NULL,
    code TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL);
CREATE TABLE attendance (id INTEGER PRIMARY KEY,
    person_id INTEGER NOT NULL REFERENCES people(id) ON DELETE CASCADE,
    day TEXT NOT NULL, first_seen TEXT NOT NULL, last_seen TEXT NOT NULL,
    score REAL NOT NULL, UNIQUE (person_id, day));
INSERT INTO people VALUES (1, 'Asha', 'A1', '2026-01-01');
"""


class UpgradeTest(unittest.TestCase):
    def test_each_old_day_becomes_a_session(self):
        today = stamp()[:10]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "old.db"
            raw = sqlite3.connect(path)
            raw.executescript(OLD)
            for day in ("2026-01-02", today):
                raw.execute("INSERT INTO attendance (person_id, day, first_seen, last_seen, score) "
                            "VALUES (1, ?, '09:00:00', '10:00:00', 0.9)", (day,))
            raw.commit()
            raw.close()

            Database(path)
            db = Database(path)          # a second start changes nothing
            (old,), (new,) = db.sessions_on("2026-01-02"), db.sessions_on(today)
            self.assertEqual(old["ended_at"], "2026-01-02 10:00:00")
            self.assertIsNone(new["ended_at"])
            for session in (old, new):
                self.assertEqual([r["name"] for r in db.session_rows(session["id"])], ["Asha"])


if __name__ == "__main__":
    unittest.main()
