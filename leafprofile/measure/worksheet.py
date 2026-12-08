from uuid import uuid4
import json

from ..catalog import encode, now
from .sources import MeasurementError, measure_pair, text

SHEET_LIMIT = 40
ROW_LIMIT = 1_500_000

SCHEMA = """
CREATE TABLE IF NOT EXISTS measurement_sheets (
    id TEXT PRIMARY KEY, label TEXT NOT NULL, revision INTEGER NOT NULL,
    created_at TEXT NOT NULL, modified_at TEXT NOT NULL,
    worksheet TEXT NOT NULL
);
"""


def card_summary(item, *, detailed=False):
    saved = json.loads(item["worksheet"])
    result = {"id": item["id"], "title": item["label"], "revision": item["revision"],
              "created_at": item["created_at"], "modified_at": item["modified_at"],
              "sources": [part["title"] for side in ("first", "second") if (part := saved["measures"][side])],
              "note_count": len(saved["journal"])}
    if detailed:
        result.update(saved)
    return result


class Worksheets:
    def __init__(self, store):
        self.store = store
        with store.connection() as db:
            db.executescript(SCHEMA)

    def list(self):
        with self.store.connection() as db:
            cursor = db.execute("SELECT * FROM measurement_sheets ORDER BY created_at DESC LIMIT ?", (SHEET_LIMIT,))
            return [card_summary(item) for item in cursor]

    def _read(self, db, identity):
        row = db.execute("SELECT * FROM measurement_sheets WHERE id = ?", (identity,)).fetchone()
        if row is None:
            raise MeasurementError("找不到这个测量单。", 404)
        return row

    def read(self, identity):
        with self.store.connection() as db:
            return card_summary(self._read(db, identity), detailed=True)

    def create(self, data):
        title = text(data.get("title"), "测量单标题", 70)
        details = text(data.get("purpose", ""), "测量目的", 360, blank=True)
        measures = measure_pair(self.store, data)
        identity = uuid4().hex
        stamp = now()
        encoded = self.pack({"measures": measures, "purpose": details, "journal": []})
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            count = db.execute("SELECT COUNT(*) FROM measurement_sheets").fetchone()[0]
            if count >= SHEET_LIMIT:
                raise MeasurementError("试测档案最多存 40 份，可先移除旧测量单。")
            db.execute("INSERT INTO measurement_sheets VALUES (?, ?, 1, ?, ?, ?)",
                       (identity, title, stamp, stamp, encoded))
        return self.read(identity)

    def pack(self, snapshot):
        data = encode(snapshot)
        if len(data.encode("utf-8")) > ROW_LIMIT:
            raise MeasurementError("这份测量单超出允许的容量。")
        return data

    def change(self, identity, body):
        expected = body.get("revision")
        operation = body.get("operation")
        if type(expected) is not int or expected < 1:
            raise MeasurementError("需要当前看到的测量单修订。")
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            item = self._read(db, identity)
            if item["revision"] != expected:
                raise MeasurementError("档案已更新，请重新打开。", 409)
            if operation == "remove":
                db.execute("DELETE FROM measurement_sheets WHERE id = ?", (identity,))
                return {"removed": identity}
            if operation != "note":
                raise MeasurementError("未识别这项测量单操作。")
            value = json.loads(item["worksheet"])
            if len(value["journal"]) >= 28:
                raise MeasurementError("每份测量单可添加 28 条现场说明。")
            category = body.get("category")
            if category not in ("日常复核", "说明", "重测安排"):
                raise MeasurementError("须选一个现场说明类别。")
            line = text(body.get("text"), "现场说明", 300)
            value["journal"].append({"category": category, "text": line, "created": now()})
            data = self.pack(value)
            db.execute("UPDATE measurement_sheets SET revision = ?, modified_at = ?, worksheet = ? WHERE id = ?",
                       (expected + 1, now(), data, identity))
        return self.read(identity)

