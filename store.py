"""Everything saved on disk: one SQLite file in the data folder."""
import json
import sqlite3
import tempfile
import threading
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
CATALOGUE = HERE / "banks.json"

SCHEMA = """
CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS items (id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, value TEXT);
CREATE TABLE IF NOT EXISTS facts (bank_id TEXT, kind TEXT, value TEXT, manual INTEGER DEFAULT 0,
                                  fetched TEXT, PRIMARY KEY (bank_id, kind));
CREATE TABLE IF NOT EXISTS scores (day TEXT, bank_id TEXT, score REAL, PRIMARY KEY (day, bank_id));
"""


class Store:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.path = self.folder / "housefund.db"
        self.lock = threading.RLock()
        self.db = sqlite3.connect(self.path, check_same_thread=False)
        self.db.executescript(SCHEMA)
        self.rev = 1

    def _run(self, sql, args=(), write=True):
        with self.lock, self.db:
            cur = self.db.execute(sql, args)
            if write:
                self.rev += 1
            return cur

    def get(self, key, default=None):
        row = self._run("SELECT value FROM kv WHERE key=?", (key,), False).fetchone()
        return json.loads(row[0]) if row else default

    def set(self, key, value, quiet=False):
        """quiet: do not tell the open screens that something changed."""
        with self.lock:
            rev = self.rev
            self._run("INSERT OR REPLACE INTO kv VALUES (?,?)", (key, json.dumps(value)))
            if quiet:
                self.rev = rev

    # holdings, to-dos, events and custom banks are all small records of one "kind"
    def items(self, kind):
        rows = self._run("SELECT id, value FROM items WHERE kind=? ORDER BY id", (kind,), False).fetchall()
        return [{**json.loads(v), "id": i} for i, v in rows]

    def save_item(self, kind, value, item_id=None):
        value = json.dumps({k: v for k, v in value.items() if k != "id"})
        if item_id:
            if not self._run("UPDATE items SET value=? WHERE id=? AND kind=?", (value, item_id, kind)).rowcount:
                raise KeyError("That entry no longer exists. It may have been deleted on another device.")
            return item_id
        return self._run("INSERT INTO items (kind, value) VALUES (?,?)", (kind, value)).lastrowid

    def delete_item(self, kind, item_id):
        self._run("DELETE FROM items WHERE id=? AND kind=?", (item_id, kind))

    def facts(self):
        rows = self._run("SELECT bank_id, kind, value, manual, fetched FROM facts", (), False).fetchall()
        out = {}
        for b, k, v, manual, fetched in rows:
            out.setdefault(b, {})[k] = {**json.loads(v), "manual": bool(manual), "fetched": fetched}
        return out

    def set_fact(self, bank_id, kind, value, manual=False):
        self._run("INSERT OR REPLACE INTO facts VALUES (?,?,?,?,?)",
                  (bank_id, kind, json.dumps(value), int(manual), datetime.now().isoformat(timespec="minutes")))

    def clear_fact(self, bank_id, kind):
        self._run("DELETE FROM facts WHERE bank_id=? AND kind=?", (bank_id, kind))

    def record_scores(self, day, scores):
        with self.lock, self.db:
            self.db.executemany("INSERT OR REPLACE INTO scores VALUES (?,?,?)",
                                [(day, b, s) for b, s in scores.items() if s is not None])

    def score_history(self):
        out = {}
        for d, b, s in self._run("SELECT day, bank_id, score FROM scores ORDER BY day", (), False):
            out.setdefault(b, []).append([d, s])
        return out

    def pack(self):
        """Everything as one file for another computer, without the PIN or signed-in devices."""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "copy.db"
            self.backup(path)
            db = sqlite3.connect(path)
            with db:
                db.execute("DELETE FROM kv WHERE key IN ('pin', 'sessions')")
                row = db.execute("SELECT value FROM kv WHERE key='settings'").fetchone()
                if row:
                    db.execute("UPDATE kv SET value=? WHERE key='settings'", (json.dumps({**json.loads(row[0]), "sharing": False}),))
            db.execute("VACUUM")
            db.close()
            return path.read_bytes()

    def unpack(self, raw):
        """Replaces everything with a file made by pack(), after keeping a backup. This computer's PIN is kept."""
        if raw[:16] != b"SQLite format 3\0":
            raise ValueError("That is not a Couple Hub transfer file")
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            path = Path(tmp) / "in.db"
            path.write_bytes(raw)
            src = sqlite3.connect(path)
            try:
                want = {"kv": 2, "items": 3, "facts": 5, "scores": 3}
                if src.execute("PRAGMA integrity_check").fetchone()[0] != "ok" or src.execute("SELECT 1 FROM sqlite_master WHERE type IN ('trigger', 'view')").fetchone() \
                        or any(len(src.execute(f"PRAGMA table_info({t})").fetchall()) != n for t, n in want.items()):
                    raise ValueError("That transfer file is damaged or from a different app")
                (self.folder / "backups").mkdir(exist_ok=True)
                with self.lock:
                    self.backup(self.folder / "backups" / f"housefund-{datetime.now():%Y%m%d-%H%M%S}-before-transfer.db")
                    mine = {k: self.get(k) for k in ("pin", "sessions")}
                    src.backup(self.db)
                    for k, v in mine.items():
                        if v is not None:
                            self.set(k, v)
                    self.rev += 1
            except sqlite3.DatabaseError:
                raise ValueError("That transfer file is damaged")
            finally:
                src.close()

    def backup(self, target):
        with self.lock:
            dst = sqlite3.connect(target)
            with dst:
                self.db.backup(dst)
            dst.close()
