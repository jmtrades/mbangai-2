"""Inspect one workspace SQLite database. An explicit --apply is required to change it."""

import argparse
import json
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from operator_ai.memory import migrate


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace", type=Path)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    c = sqlite3.connect(
        args.workspace.resolve(strict=True).as_uri()
        + ("?mode=rw" if args.apply else "?mode=ro"),
        uri=True,
        timeout=15,
    )
    c.row_factory = sqlite3.Row
    try:
        with c:
            c.execute("BEGIN IMMEDIATE" if args.apply else "BEGIN")
            print(json.dumps(migrate(c, args.apply)))
    finally:
        c.close()


if __name__ == "__main__":
    main()
