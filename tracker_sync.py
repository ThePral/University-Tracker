"""User-initiated, whole-library sync through a private folder."""
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
import os
import re
from uuid import uuid4

from PySide6.QtCore import QLockFile

from tracker_storage import connect, read_programs, temporary_path

SHARED_FILE = "UniversityTracker-sync.sqlite3"


@dataclass(frozen=True)
class Copy:
    revision: str
    active: int
    deleted: int
    files: int
    versions: int
    size: int
    entries: dict = field(default_factory=dict, repr=False)

    def describe(self):
        if not self.revision:
            return "No database yet"
        return (f"Programs {self.active}  ·  In bin {self.deleted}  ·  Documents {self.files}  ·  "
                f"Versions {self.versions}  ·  {self.size / 1048576:.2f} MB")


@dataclass(frozen=True)
class Preview:
    folder: Path
    local: Copy
    shared: Copy
    status: str
    actions: tuple[str, ...]

    def differences(self):
        local, shared = self.local.entries, self.shared.entries
        for key in sorted(local.keys() | shared.keys()):
            if key not in shared:
                yield "Only here", local[key][0]
            elif key not in local:
                yield "Only shared", shared[key][0]
            elif local[key] != shared[key]:
                before, after = local[key][0], shared[key][0]
                yield "Different", before if before == after else f"{before}  /  {after}"


def inspect(path, validate, verify=False):
    if not path.exists():
        return Copy("", 0, 0, 0, 0, 0)
    if not path.is_file() or path.is_symlink():
        raise ValueError("Choose a regular database file.")
    with closing(connect(path)) as db:
        db.execute("BEGIN")
        revision, (records, trash) = read_programs(db)
        if not re.fullmatch("[0-9a-f]{32}", revision):
            raise ValueError("Invalid database revision.")
        for record in records + trash:
            validate(record)
        if db.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("Broken links in the database.")
        entries = {}
        for record in records + trash:
            label = " · ".join(record.get(k, "") for k in ("University", "Program Name", "Country"))
            entries["p" + record.uid] = (label, record)
        docs = db.execute("SELECT id, name, category, expires FROM documents").fetchall()
        for uid, name, category, expires in docs:
            entries["d" + uid] = ("File · " + name, category, expires, [], [])
        versions = 0
        for uid, n, filename, added, size in db.execute(
                "SELECT document, version, filename, added, length(data) FROM versions ORDER BY document, version"):
            entries["d" + uid][3].append((n, filename, added, size))
            versions += 1
        for uid, program, item in db.execute("SELECT * FROM links ORDER BY document, program, item"):
            entries["d" + uid][4].append((program, item))
        if verify and db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise ValueError("Database integrity check failed.")
        return Copy(revision, len(records), len(trash), len(docs), versions, path.stat().st_size, entries)


class FolderSync:
    """Track both revisions because restore assigns a fresh local revision."""
    def __init__(self, store, settings):
        self.store = store
        self.settings = settings
        self.key = "sync/" + store.path.resolve().as_posix().replace(":", "_") + "/"

    def folder(self):
        return self.settings.value(self.key + "folder", "", type=str)

    def disconnect(self):
        self.settings.remove(self.key.rstrip("/"))

    def preview(self, folder):
        if not folder or not Path(folder).is_dir():
            raise ValueError("Choose an available private sync folder.")
        folder = Path(folder).resolve()
        if folder.is_relative_to(self.store.folder.resolve()):
            raise ValueError("Choose a sync folder outside the live data folder and backups.")
        target = folder / SHARED_FILE
        self.store.check_destination(target)
        extras = (p for p in folder.glob("UniversityTracker-sync*.sqlite3*") if p != target)
        if target.is_symlink() or any(p.is_file() for p in extras):
            raise ValueError("Resolve extra sync copies or database side files in this folder first.")
        local = inspect(self.store.path, self.store.validate)
        if local.revision != (self.store.revision or ""):
            raise ValueError("Another window saved changes. Reload data before syncing.")
        shared = inspect(target, self.store.validate)
        known = str(folder) == self.folder()
        same_local = known and local.revision == self.settings.value(self.key + "local")
        same_remote = known and shared.revision == self.settings.value(self.key + "shared")
        if not local.revision and not shared.revision:
            status, actions = "Save a program or document first", ()
        elif not shared.revision:
            status, actions = "No shared copy found", ("Publish",)
        elif not local.revision:
            status, actions = "Shared library available", ("Receive",)
        elif local.revision == shared.revision or (same_local and same_remote):
            status, actions = "Up to date", ()
        elif same_remote:
            status, actions = "Local changes ready to publish", ("Publish",)
        elif same_local:
            status, actions = "Shared changes ready to receive", ("Receive",)
        else:
            status, actions = "Different copies · choose which library to keep", ("Publish", "Receive")
        return Preview(folder, local, shared, status, actions)

    def sync(self, expected, action):
        if action not in expected.actions:
            raise ValueError("Choose an available sync direction.")
        folder = expected.folder
        lock = QLockFile(str(folder / ".UniversityTracker.lock"))
        lock.setStaleLockTime(0)
        if not lock.tryLock(0):
            raise ValueError("This folder is busy. Wait for the other sync to finish.")
        try:
            if self.preview(folder) != expected:
                raise ValueError("A library changed after preview. Check again before proceeding.")
            target = folder / SHARED_FILE
            if action == "Publish":
                with temporary_path(folder) as pending:
                    self.store.backup(pending)
                    if inspect(pending, self.store.validate, verify=True).revision != expected.local.revision:
                        raise ValueError("Local changes detected. Reload before publishing.")
                    if expected.shared.revision:
                        inspect(target, self.store.validate, verify=True)
                        history = folder / "Previous copies"
                        history.mkdir(exist_ok=True)
                        if history.resolve().parent != folder:
                            raise ValueError("Choose an ordinary folder for previous copies.")
                        name = datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid4().hex[:8] + ".sqlite3"
                        with temporary_path(history) as previous:
                            with closing(connect(target)) as source, closing(connect(previous, "rw")) as dest:
                                source.backup(dest)
                            os.replace(previous, history / name)
                    if self.preview(folder) != expected:
                        raise ValueError("The preview is out of date. Check again.")
                    os.replace(pending, target)
                remote_revision = expected.local.revision
            else:
                self.store.restore(target, expected_revision=expected.shared.revision)
                remote_revision = expected.shared.revision
            self.settings.setValue(self.key + "folder", str(folder))
            self.settings.setValue(self.key + "local", self.store.revision)
            self.settings.setValue(self.key + "shared", remote_revision)
            self.settings.setValue(self.key + "time", datetime.now().strftime("%d %b %Y, %H:%M"))
            self.settings.sync()
        finally:
            lock.unlock()
