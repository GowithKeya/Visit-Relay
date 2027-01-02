"""Make and restore private, consistent Visit Relay SQLite snapshots.

Never chooses a database automatically. Both paths are supplied by the operator.
This helper does not upload, send, overwrite, or replace a running database.
"""
from __future__ import annotations

import argparse
import os
import sqlite3
import tempfile
import time
from contextlib import closing
from pathlib import Path


REQUIRED_TABLES = {"businesses", "customers", "sessions", "attendance", "outbox"}


def _readonly(path: Path) -> sqlite3.Connection:
    # The URI handles spaces and reserved path characters on Windows and Linux.
    return sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=5)


def _verify(db: sqlite3.Connection) -> None:
    table_names = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if not REQUIRED_TABLES <= table_names:
        raise ValueError("Not a Visit Relay SQLite database")
    if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
        raise ValueError("SQLite integrity check failed")
    if db.execute("PRAGMA foreign_key_check").fetchone() is not None:
        raise ValueError("Foreign key check failed")


def snapshot(source: Path, destination: Path, *, restore: bool = False, timeout: float = 60) -> None:
    """Copy using SQLite's online backup API, verify, then publish without overwrite.

    Restore always creates a separate file and revokes restored login sessions.
    Never automatically activate the restored file.
    """
    src = Path(source).resolve(strict=True)
    if not src.is_file():
        raise ValueError("Source must be a regular file")
    if not 0 < timeout <= 600:
        raise ValueError("Timeout must be between 0 and 600 seconds")
    target_arg = Path(destination)
    parent = target_arg.parent.resolve(strict=True)
    dest = parent / target_arg.name
    if dest.is_relative_to(Path(__file__).resolve().parent):
        raise ValueError("Keep database snapshots outside the source repository")
    if dest.suffix.lower() != ".sqlite3":
        raise ValueError("Destination must use the .sqlite3 extension")
    if os.path.lexists(dest):
        raise FileExistsError("Destination already exists; refusing to overwrite")
    if not parent.is_dir():
        raise ValueError("Destination parent must already be a private directory")

    fd, tmp_name = tempfile.mkstemp(prefix=".visitrelay-snapshot-", suffix=".sqlite3", dir=parent)
    os.close(fd)
    temporary = Path(tmp_name)
    deadline = time.monotonic() + timeout

    def progress(status, remaining, total):
        if time.monotonic() > deadline:
            raise TimeoutError("Snapshot timed out; original database is unchanged")

    try:
        with closing(_readonly(src)) as original, closing(sqlite3.connect(temporary, timeout=5)) as copy:
            # backup() includes committed WAL content without guessing WAL/shm filenames.
            original.backup(copy, pages=256, progress=progress, sleep=0.1)
            copy.execute("PRAGMA journal_mode=DELETE")
            _verify(copy)
            if restore:
                # A restored snapshot must not resurrect authenticated sessions.
                copy.execute("DELETE FROM sessions")
                copy.commit()
                _verify(copy)
        # Windows requires a writable handle for fsync; only the temporary snapshot is opened.
        with temporary.open("r+b") as f:
            os.fsync(f.fileno())
        # Hard link publishes the complete snapshot atomically, and fails if a
        # concurrent process created the destination. No rename/replace fallback.
        os.link(temporary, dest)
    finally:
        temporary.unlink(missing_ok=True)
        # A failed attempt may leave SQLite sidecars; never leave copies behind.
        for suffix in ("-wal", "-shm", "-journal"):
            Path(str(temporary) + suffix).unlink(missing_ok=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("backup", "restore"))
    parser.add_argument("source", type=Path, help="Explicit original SQLite file")
    parser.add_argument("destination", type=Path, help="New .sqlite3 file in a private existing directory")
    parser.add_argument("--timeout", type=float, default=60, help="Backup copy deadline in seconds")
    args = parser.parse_args()
    try:
        snapshot(args.source, args.destination, restore=args.operation == "restore", timeout=args.timeout)
    except (OSError, sqlite3.Error, ValueError) as exc:
        parser.exit(1, f"Snapshot failed ({type(exc).__name__}); original file was not replaced.\n")
    print("Verified snapshot created. Keep this private; it contains customer data.")
    if args.operation == "restore":
        print("Restored into a new file, with login sessions removed. Review queued reminders before activating it.")


if __name__ == "__main__":
    main()
