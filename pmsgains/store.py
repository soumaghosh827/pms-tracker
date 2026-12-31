"""Local SQLite store, kept separately for each PMS: files, confirmed names and closing lots."""
import contextlib
import csv
import datetime as dt
import hashlib
import json
import shutil
import sqlite3
from pathlib import Path

from pmsgains.core.models import Transfer, TransferRow
from pmsgains.ledger.register import Register

LOT_COLUMNS = ["security", "purchase_date", "quantity", "cost_per_unit", "status", "source", "entry_date",
               "order_date"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS pms (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE COLLATE NOCASE);
CREATE TABLE IF NOT EXISTS files (pms INTEGER NOT NULL, kind TEXT NOT NULL, quarter_end TEXT NOT NULL,
    sha TEXT NOT NULL, path TEXT NOT NULL, UNIQUE (pms, kind, quarter_end, sha));
CREATE TABLE IF NOT EXISTS names (pms INTEGER NOT NULL, id TEXT NOT NULL, name TEXT NOT NULL, note TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS lots (pms INTEGER NOT NULL, quarter_end TEXT NOT NULL, security TEXT, purchase_date TEXT,
    quantity TEXT, cost_per_unit TEXT, status TEXT, source TEXT, entry_date TEXT, order_date TEXT);
CREATE TABLE IF NOT EXISTS transfers (id INTEGER PRIMARY KEY, pms INTEGER NOT NULL, lot_source TEXT NOT NULL,
    entered TEXT NOT NULL, order_by TEXT NOT NULL, rows TEXT NOT NULL, note TEXT NOT NULL, added TEXT NOT NULL,
    UNIQUE (pms, lot_source, entered));
CREATE TABLE IF NOT EXISTS actions (id INTEGER PRIMARY KEY, pms INTEGER NOT NULL, quarter_end TEXT NOT NULL,
    security TEXT NOT NULL, type TEXT NOT NULL, date TEXT NOT NULL, value REAL NOT NULL, added TEXT NOT NULL,
    UNIQUE (pms, security, type, date));
"""


class Store:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        with self._db() as db:
            db.executescript(SCHEMA)
            have = {r[1] for r in db.execute("PRAGMA table_info(lots)")}
            for column in ("entry_date", "order_date"):  # databases made before transfer corrections
                if column not in have:
                    db.execute(f"ALTER TABLE lots ADD COLUMN {column} TEXT")

    @contextlib.contextmanager
    def _db(self):
        """One transaction: saved in full or not at all."""
        db = sqlite3.connect(self.folder / "pms.db")
        try:
            with db:
                yield db
        finally:
            db.close()

    def add_pms(self, name: str) -> int:
        if not name.strip():
            raise ValueError("empty PMS name")
        with self._db() as db:
            return db.execute("INSERT INTO pms (name) VALUES (?)", (name.strip(),)).lastrowid

    def rename_pms(self, pms: int, name: str) -> None:
        if not name.strip():
            raise ValueError("empty PMS name")
        with self._db() as db:
            if not db.execute("UPDATE pms SET name = ? WHERE id = ?", (name.strip(), pms)).rowcount:
                raise ValueError("no such PMS")

    def delete_pms(self, pms: int) -> Path:
        """Remove a PMS. Its data is moved to data/deleted/, not destroyed."""
        pms = int(pms)
        if pms not in dict(self.pms_list()):
            raise ValueError("no such PMS")
        kept = self.folder / "deleted" / f"{dt.datetime.now():%Y%m%d-%H%M%S-%f}-pms{pms}"
        kept.mkdir(parents=True)
        shutil.copy2(self.folder / "pms.db", kept / "pms.db")
        moved = []
        try:
            for part in (f"files/{pms}", f"runs/{pms}", f"setup/{pms}", f"typed_rates/{pms}.csv"):
                source, target = self.folder / part, kept / part
                if source.exists():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    source.rename(target)
                    moved.append((source, target))
            with self._db() as db:
                for table in ("files", "names", "lots", "actions", "transfers"):
                    db.execute(f"DELETE FROM {table} WHERE pms = ?", (pms,))
                db.execute("DELETE FROM pms WHERE id = ?", (pms,))
        except Exception:
            for source, target in moved:  # all or nothing, e.g. a file is open in Excel
                target.rename(source)
            raise
        return kept

    def pms_list(self) -> list[tuple[int, str]]:
        with self._db() as db:
            return db.execute("SELECT id, name FROM pms ORDER BY name").fetchall()

    def add_file(self, pms: int, kind: str, quarter_end: dt.date, source) -> Path:
        """Keep a private copy. An earlier file is never overwritten."""
        source = Path(source)
        sha = hashlib.sha256(source.read_bytes()).hexdigest()
        target = self.folder / "files" / str(pms) / sha[:12] / source.name
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            shutil.copy2(source, target)
        with self._db() as db:  # adding the same file again makes it the latest
            db.execute("INSERT OR REPLACE INTO files VALUES (?, ?, ?, ?, ?)",
                       (pms, kind, quarter_end.isoformat(), sha, target.relative_to(self.folder).as_posix()))
        return target

    def files(self, pms: int, quarter_end: dt.date) -> dict[str, Path]:
        """The latest file of each kind."""
        with self._db() as db:
            rows = db.execute("SELECT kind, path FROM files WHERE pms = ? AND quarter_end = ? ORDER BY rowid",
                              (pms, quarter_end.isoformat())).fetchall()
        return {kind: self.folder / path for kind, path in rows}

    def add_entry(self, pms: int, quarter_end: dt.date, security: str, kind: str, day: dt.date, value: float):
        """A split or bonus typed in the app. The same one twice is refused."""
        with self._db() as db:
            db.execute("INSERT INTO actions (pms, quarter_end, security, type, date, value, added) "
                       "VALUES (?, ?, ?, ?, ?, ?, ?)",
                       (pms, quarter_end.isoformat(), security, kind, day.isoformat(), value,
                        dt.date.today().isoformat()))

    def entries(self, pms: int, quarter_end: dt.date) -> list[dict]:
        keys = ("id", "security", "type", "date", "value", "added")
        with self._db() as db:
            rows = db.execute(f"SELECT {', '.join(keys)} FROM actions WHERE pms = ? AND quarter_end = ? "
                              "ORDER BY date, id", (pms, quarter_end.isoformat())).fetchall()
        return [dict(zip(keys, r)) for r in rows]

    def remove_entry(self, pms: int, entry: int) -> None:
        with self._db() as db:
            db.execute("DELETE FROM actions WHERE pms = ? AND id = ?", (pms, entry))

    def save_transfer(self, pms: int, source: str, entered: str, order_by: str, rows: list, note: str) -> None:
        """One correction per purchase. Saving it again replaces it."""
        with self._db() as db:
            db.execute("INSERT OR REPLACE INTO transfers (pms, lot_source, entered, order_by, rows, note, added) "
                       "VALUES (?, ?, ?, ?, ?, ?, ?)",
                       (pms, source, entered, order_by, json.dumps(rows), note, dt.date.today().isoformat()))

    def transfers(self, pms: int) -> list[dict]:
        keys = ("id", "source", "entered", "order_by", "rows", "note", "added")
        with self._db() as db:
            found = db.execute("SELECT id, lot_source, entered, order_by, rows, note, added FROM transfers "
                               "WHERE pms = ? ORDER BY id", (pms,)).fetchall()
        return [{**dict(zip(keys, r)), "rows": json.loads(r[4])} for r in found]

    def corrections(self, pms: int) -> dict:
        """The saved corrections in the form the calculation takes."""
        return {(t["source"], dt.date.fromisoformat(t["entered"])):
                Transfer(tuple(TransferRow(dt.date.fromisoformat(r["bought"]), r["quantity"], r["rate"])
                               for r in t["rows"]), t["order_by"])
                for t in self.transfers(pms)}

    def remove_transfer(self, pms: int, transfer: int) -> None:
        with self._db() as db:
            db.execute("DELETE FROM transfers WHERE pms = ? AND id = ?", (pms, transfer))

    def save_register(self, pms: int, register: Register) -> None:
        with self._db() as db:
            db.execute("DELETE FROM names WHERE pms = ?", (pms,))
            db.executemany("INSERT INTO names VALUES (?, ?, ?, ?)", [(pms, *row) for row in register.rows])

    def load_register(self, pms: int) -> Register:
        with self._db() as db:  # row order matters: the first spelling is the main one
            return Register(db.execute("SELECT id, name, note FROM names WHERE pms = ? ORDER BY rowid", (pms,)))

    def save_closing(self, pms: int, quarter_end: dt.date, path) -> int:
        """Store a run's closing lots. A rerun replaces that quarter. Held lots are refused."""
        with open(path, newline="", encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
        if any(r["status"] != "ok" for r in rows):
            raise ValueError("closing lots include held securities; resolve them first")
        end = quarter_end.isoformat()
        with self._db() as db:
            db.execute("DELETE FROM lots WHERE pms = ? AND quarter_end = ?", (pms, end))
            db.executemany(f"INSERT INTO lots VALUES ({', '.join('?' * (len(LOT_COLUMNS) + 2))})",
                           [(pms, end, *(r.get(c) or "" for c in LOT_COLUMNS)) for r in rows])
        return len(rows)

    def export_closing(self, pms: int, quarter_end: dt.date, path) -> bool:
        """Write the opening file for the next quarter. False if nothing is stored."""
        with self._db() as db:
            rows = db.execute(f"SELECT {', '.join(LOT_COLUMNS)} FROM lots WHERE pms = ? AND quarter_end = ? "
                              "ORDER BY rowid", (pms, quarter_end.isoformat())).fetchall()
        if not rows:
            return False
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(LOT_COLUMNS)
            w.writerows(rows)
        return True
