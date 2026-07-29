"""Initialize the LocalFile AI SQLite database."""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.core.config import SQLITE_PATH
from app.db.sqlite import init_db


def main() -> int:
    init_db()
    print(f"SQLite DB ready: {SQLITE_PATH.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
