"""Transactional local storage for programs, reusable documents and their versions."""
from __future__ import annotations

from collections import defaultdict
from contextlib import closing, contextmanager, nullcontext
from datetime import date, datetime
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
from uuid import uuid4

from tracker_details import checklist_items

FILE_NAME = "universities.sqlite3"
MAX_FILE = 50 * 1024 * 1024
SCHEMA = (
    "CREATE TABLE state (schema_version INTEGER PRIMARY KEY, revision TEXT NOT NULL)",
    """CREATE TABLE programs (
        id TEXT PRIMARY KEY NOT NULL, position INTEGER NOT NULL,
        deleted INTEGER NOT NULL CHECK(deleted IN (0,1)), fields TEXT NOT NULL)""",
    """CREATE TABLE documents (
        id TEXT PRIMARY KEY NOT NULL, name TEXT NOT NULL, category TEXT NOT NULL, expires TEXT NOT NULL)""",
    """CREATE TABLE versions (
        document TEXT REFERENCES documents ON DELETE CASCADE, version INTEGER NOT NULL,
        filename TEXT NOT NULL, added TEXT NOT NULL, data BLOB NOT NULL,
        PRIMARY KEY(document, version)) WITHOUT ROWID""",
    """CREATE TABLE links (
        document TEXT REFERENCES documents ON DELETE CASCADE,
        program TEXT REFERENCES programs ON DELETE CASCADE, item TEXT NOT NULL,
        PRIMARY KEY(document, program, item)) WITHOUT ROWID""",
)


class Program(dict):
    """Keep the database identity out of editable and exported fields."""
    def __init__(self, fields, uid=None):
        super().__init__(fields)
        self.uid = uid or uuid4().hex

    def copy(self):
        return Program(self, self.uid)


@contextmanager
def temporary_path(folder):
    with tempfile.NamedTemporaryFile(dir=folder, delete=False) as temp:
        path = Path(temp.name)
    try:
        yield path
    finally:
        path.unlink(missing_ok=True)


def connect(path, mode="ro"):
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=" + mode, uri=True)
    db.execute("PRAGMA foreign_keys = ON")
    db.execute("PRAGMA trusted_schema = OFF")
    db.row_factory = sqlite3.Row
    return db


def read_programs(db, prefix=""):
    states = db.execute(f"SELECT schema_version, revision FROM {prefix}state").fetchall()
    if len(states) != 1 or states[0][0] != 1:
        raise ValueError("This database requires a different version of University Tracker.")
    groups = ([], [])
    for row in db.execute(f"SELECT * FROM {prefix}programs ORDER BY position"):
        fields = json.loads(row["fields"])
        if not isinstance(fields, dict) or not all(isinstance(v, str) for v in fields.values()):
            raise ValueError("Damaged program data.")
        groups[row["deleted"]].append(Program(fields, row["id"]))
    return states[0][1], groups


class Database:
    def load(self):
        if self.path.exists():
            with closing(connect(self.path)) as db:
                db.execute("BEGIN")
                self.revision, (self.records, self.trash) = read_programs(db)
        elif self.legacy_path.is_file():
            records, trash = self.read_excel(self.legacy_path)
            self.records, self.trash = records, trash
            self.revision = None
            self.save()
        else:
            self.revision = None
            self.records, self.trash = [], []
        self.remember()

    def remember(self):
        self.saved = ([r.copy() for r in self.records], [r.copy() for r in self.trash])

    def rollback(self):
        self.records, self.trash = ([r.copy() for r in group] for group in self.saved)

    @staticmethod
    def read(path):
        with closing(connect(path)) as db:
            return read_programs(db)[1]

    def check_destination(self, target):
        for protected in (self.path, self.legacy_path, self.path.with_name(FILE_NAME + "-journal")):
            if target.resolve() == protected.resolve() or (
                    target.exists() and protected.exists() and target.samefile(protected)):
                raise ValueError("Choose a separate file outside the live database and migration workbook.")

    def backup(self, target):
        self.check_destination(target)
        with temporary_path(target.parent) as pending:
            with closing(connect(self.path)) as source, closing(sqlite3.connect(pending)) as copy:
                source.backup(copy)
            os.replace(pending, target)

    def snapshots(self):
        snapshots = []
        for path in self.backups.glob("auto_*.sqlite3"):
            if not path.is_file() or not re.fullmatch(r"auto_\d{8}_\d{6}_\d{6}\.sqlite3", path.name):
                continue
            try:
                datetime.strptime(path.stem, "auto_%Y%m%d_%H%M%S_%f")
            except ValueError:
                continue
            snapshots.append(path)
        return sorted(snapshots, reverse=True)

    def snapshot(self, force=False):
        if not self.path.exists() or (self.frequency == "Off" and not force):
            return []
        now = datetime.now()
        previous = self.snapshots()
        if (not force and self.frequency == "Once a day" and previous
                and previous[0].name.startswith(now.strftime("auto_%Y%m%d_"))):
            return []
        self.backups.mkdir(exist_ok=True)
        self.backup(self.backups / now.strftime("auto_%Y%m%d_%H%M%S_%f.sqlite3"))
        return previous[max(1, self.retention) - 1:]

    @contextmanager
    def change(self, force_backup=False):
        """Serialize saves, checking for stale windows before taking a pre-change copy."""
        fresh = self.revision is None
        revision = uuid4().hex
        destination = temporary_path(self.folder) if fresh else nullcontext(self.path)
        with destination as path:
            with closing(connect(path, "rw")) as db, db:
                db.execute("BEGIN IMMEDIATE")
                if fresh:
                    for statement in SCHEMA:
                        db.execute(statement)
                    db.execute("INSERT INTO state VALUES (1, ?)", (revision,))
                    expired = []
                else:
                    if db.execute("SELECT revision FROM state").fetchone()[0] != self.revision:
                        raise ValueError("Another window saved changes. Reload data in Data tools and try again.")
                    expired = self.snapshot(force_backup)
                    db.execute("UPDATE state SET revision=?", (revision,))
                yield db
            if fresh:
                # Publish only a complete first save. Never replace a concurrent migration.
                if os.name == "nt":
                    os.rename(path, self.path)
                else:
                    os.link(path, self.path)
        self.revision = revision
        for old in expired:
            try:
                old.unlink(missing_ok=True)
            except OSError:
                pass  # Retry locked copies on the next rotation.

    def restore_snapshot(self, path):
        if path not in self.snapshots():
            raise ValueError("Choose an existing automatic backup.")
        self.restore(path)

    def restore(self, path, *, expected_revision=None):
        self.check_destination(path)
        try:
            with self.change(force_backup=True) as db:
                db.execute("ATTACH DATABASE ? AS prior", (path.resolve().as_uri() + "?mode=ro",))
                if db.execute("PRAGMA prior.quick_check").fetchone()[0] != "ok":
                    raise ValueError("The backup is damaged.")
                revision, (records, trash) = read_programs(db, "prior.")
                if expected_revision is not None and revision != expected_revision:
                    raise ValueError("The shared copy changed. Preview it again before receiving.")
                for record in records + trash:
                    self.validate(record)
                db.execute("DELETE FROM documents")
                db.execute("DELETE FROM programs")
                for table in ("programs", "documents", "versions", "links"):
                    db.execute(f"INSERT INTO {table} SELECT * FROM prior.{table}")
                if db.execute("""SELECT 1 FROM versions WHERE typeof(data) != 'blob'
                                  OR length(data) > ? OR version < 1 LIMIT 1""", (MAX_FILE,)).fetchone():
                    raise ValueError("Damaged document version.")
                for row in db.execute("SELECT id, expires FROM documents"):
                    if row["expires"]:
                        date.fromisoformat(row["expires"])
                    if not db.execute("SELECT 1 FROM versions WHERE document=?", (row["id"],)).fetchone():
                        raise ValueError("Missing document versions.")
        except sqlite3.DatabaseError as exc:
            raise ValueError(f"Cannot restore the University Tracker database. {exc}") from exc
        self.records, self.trash = records, trash
        self.remember()

    def save(self):
        groups = [[r if isinstance(r, Program) else Program(r) for r in rows]
                  for rows in (self.records, self.trash)]
        rows = []
        for deleted, group in enumerate(groups):
            for position, record in enumerate(group):
                self.validate(record)
                rows.append((record.uid, position, deleted, json.dumps(record, ensure_ascii=False)))
        ids = {row[0] for row in rows}
        if len(ids) != len(rows):
            raise ValueError("A program appears twice in the database.")
        with self.change() as db:
            removed = {r[0] for r in db.execute("SELECT id FROM programs")} - ids
            db.executemany("DELETE FROM programs WHERE id=?", [(uid,) for uid in removed])
            db.executemany("""INSERT INTO programs VALUES (?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET position=excluded.position,
                deleted=excluded.deleted, fields=excluded.fields""", rows)
            # If a task is removed, keep the attachment at program level.
            linked = defaultdict(set)
            for uid, item in db.execute("SELECT program,item FROM links WHERE item != ''"):
                linked[uid].add(item)
            for record in groups[0] + groups[1]:
                if record.uid in linked:
                    valid = {task.get("token") for task in checklist_items(record.get("Document Checklist"))}
                    for item in linked[record.uid] - valid:
                        db.execute("UPDATE OR REPLACE links SET item='' WHERE program=? AND item=?",
                                   (record.uid, item))
        self.records, self.trash = groups
        self.remember()

    def documents(self):
        if self.revision is None:
            return []
        with closing(connect(self.path)) as db:
            db.execute("BEGIN")
            docs = {r["id"]: dict(r, links=[], versions=[]) for r in db.execute(
                "SELECT * FROM documents ORDER BY name COLLATE NOCASE")}
            for row in db.execute("SELECT * FROM links"):
                docs[row["document"]]["links"].append((row["program"], row["item"]))
            for row in db.execute("""SELECT document,version,added,filename,length(data) AS size
                                     FROM versions ORDER BY document,version DESC"""):
                docs[row["document"]]["versions"].append(dict(row))
            return list(docs.values())

    def contents(self, doc, version):
        with closing(connect(self.path)) as db:
            row = db.execute("SELECT data FROM versions WHERE document=? AND version=?", (doc, version)).fetchone()
            if not row:
                raise ValueError("Document unavailable. Reload data in Data tools.")
            return row[0]

    @staticmethod
    def _version(db, uid, path):
        if not path.is_file():
            raise ValueError("Choose individual files to attach.")
        with path.open("rb") as stream:
            data = stream.read(MAX_FILE + 1)
        if len(data) > MAX_FILE:
            raise ValueError(f"{path.name} exceeds the 50 MB per-file limit.")
        stamp = datetime.now().isoformat(sep=" ", timespec="seconds")
        db.execute("""INSERT INTO versions SELECT ?,coalesce(max(version),0)+1,?,?,?
                      FROM versions WHERE document=?""", (uid, path.name, stamp, data, uid))

    def attach(self, paths, program=None):
        added = []
        with self.change() as db:
            for path in paths:
                self.check_destination(path)
                uid = uuid4().hex
                db.execute("INSERT INTO documents VALUES (?, ?, 'Other', '')", (uid, path.name))
                self._version(db, uid, path)
                if program:
                    db.execute("INSERT INTO links VALUES (?, ?, '')", (uid, program))
                added.append(uid)
        return added

    def add_version(self, uid, path):
        self.check_destination(path)
        with self.change() as db:
            self._version(db, uid, path)

    def update_document(self, uid, name, category, expires):
        if not name.strip():
            raise ValueError("Enter a document name.")
        if expires:
            expires = date.fromisoformat(expires).isoformat()
        with self.change() as db:
            db.execute("UPDATE documents SET name=?,category=?,expires=? WHERE id=?",
                       (name.strip(), category, expires, uid))

    def delete_document(self, uid):
        with self.change() as db:
            db.execute("DELETE FROM documents WHERE id=?", (uid,))

    def link(self, uid, program, index=None):
        record = next(r for r in self.records if r.uid == program)
        token = ""
        updated = record.copy()
        if index is not None:
            items = checklist_items(record["Document Checklist"])
            token = items[index].setdefault("token", uuid4().hex)
            updated["Document Checklist"] = json.dumps(items, ensure_ascii=False, separators=(",", ":"))
            self.validate(updated)
        with self.change() as db:
            if token:
                db.execute("UPDATE programs SET fields=? WHERE id=?", (json.dumps(updated), program))
                db.execute("DELETE FROM links WHERE document=? AND program=? AND item=''", (uid, program))
            db.execute("INSERT OR IGNORE INTO links VALUES (?, ?, ?)", (uid, program, token))
        record.update(updated)
        self.remember()

    def unlink(self, uid, program, token):
        with self.change() as db:
            db.execute("DELETE FROM links WHERE document=? AND program=? AND item=?", (uid, program, token))
