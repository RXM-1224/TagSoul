"""Create consistent SQLite snapshots, including changes still in a WAL."""
import argparse
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from tagsoul_advisor.config import Settings


def snapshot(source: Path, target: Path) -> None:
    with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as origin:
        with closing(sqlite3.connect(target)) as destination:
            origin.backup(destination)
            if destination.execute("PRAGMA quick_check").fetchone() != ("ok",):
                raise RuntimeError(f"Integrity check failed for {source}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New directory for the snapshots.")
    args = parser.parse_args()
    settings = Settings.from_env()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=args.output.parent) as tmp:
        pending = Path(tmp) / "snapshot"
        pending.mkdir()
        snapshot(settings.catalog_db, pending / "catalog.sqlite")
        snapshot(settings.session_db, pending / "advisor_sessions.sqlite")
        if args.output.exists():
            raise SystemExit("Choose a new backup directory.")
        pending.rename(args.output)
    print(args.output)


if __name__ == "__main__":
    main()
