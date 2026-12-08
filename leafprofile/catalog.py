"""SQLite persistence for reference snapshots and immutable verdicts."""

from contextlib import closing, contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3

from .matcher import Reference
from .samples import references


SCHEMA = """
CREATE TABLE IF NOT EXISTS cases (
    id TEXT PRIMARY KEY, title TEXT NOT NULL, sketch TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS refs (
    id TEXT PRIMARY KEY, taxon TEXT NOT NULL, title TEXT NOT NULL,
    sketch TEXT NOT NULL, case_id TEXT UNIQUE REFERENCES cases(id)
);
CREATE TABLE IF NOT EXISTS verdicts (
    id TEXT PRIMARY KEY, case_id TEXT NOT NULL REFERENCES cases(id),
    created_at TEXT NOT NULL, result TEXT NOT NULL, reference_ids TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS verdicts_case ON verdicts(case_id);
"""


def now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as db:
            db.executescript(SCHEMA)
            db.executemany(
                "INSERT OR IGNORE INTO refs VALUES (?, ?, ?, ?, NULL)",
                [(ref["id"], ref["taxon"], ref["title"], encode(ref["sketch"])) for ref in references()],
            )

    @contextmanager
    def connection(self):
        with closing(sqlite3.connect(self.path, timeout=5)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys = ON")
            with db:
                yield db

    def snapshot(self):
        with self.connection() as db:
            return [Reference(row["id"], row["taxon"], row["title"], json.loads(row["sketch"]))
                    for row in db.execute("SELECT * FROM refs ORDER BY id")]

    def add_reference(self, ref, case_id):
        with self.connection() as db:
            changed = db.execute("INSERT INTO refs VALUES (?, ?, ?, ?, ?) ON CONFLICT(case_id) DO NOTHING",
                                 (ref.id, ref.taxon, ref.title, encode(ref.sketch), case_id)).rowcount
            if not changed:
                return dict(db.execute(
                    "SELECT id,taxon,title FROM refs WHERE case_id = ?", (case_id,)
                ).fetchone()), False
            return {"id": ref.id, "taxon": ref.taxon, "title": ref.title}, True

    def cases(self):
        with self.connection() as db:
            return [dict(row) for row in db.execute("""
                SELECT cases.id, title, cases.created_at, COUNT(verdicts.id) AS runs
                FROM cases LEFT JOIN verdicts ON cases.id = verdicts.case_id
                GROUP BY cases.id ORDER BY cases.created_at DESC, cases.id LIMIT 40
            """)]

    def get_case(self, case_id):
        with self.connection() as db:
            row = db.execute("SELECT * FROM cases WHERE id = ?", (case_id,)).fetchone()
            if row is None:
                return None
            verdicts = db.execute("""
                SELECT * FROM verdicts WHERE case_id = ? ORDER BY created_at DESC, id
            """, (case_id,))
            enrolled = db.execute("SELECT id,taxon,title FROM refs WHERE case_id = ?", (case_id,)).fetchone()
            return {
                **dict(row), "sketch": json.loads(row["sketch"]),
                "enrolled": dict(enrolled) if enrolled else None,
                "verdicts": [
                    {"id": v["id"], "created_at": v["created_at"], "result": json.loads(v["result"]),
                     "reference_ids": json.loads(v["reference_ids"])}
                    for v in verdicts
                ],
            }

    def save_verdict(self, case, verdict_id, result, reference_ids, *, new=False):
        with self.connection() as db:
            if new:
                db.execute("INSERT INTO cases VALUES (?, ?, ?, ?)",
                           (case["id"], case["title"], encode(case["sketch"]), now()))
            db.execute("INSERT INTO verdicts VALUES (?, ?, ?, ?, ?)",
                       (verdict_id, case["id"], now(), encode(result), encode(reference_ids)))
