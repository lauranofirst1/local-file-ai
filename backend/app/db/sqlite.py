"""Small SQLite repository for indexed local files."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from ..core.config import SQLITE_PATH


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def connect(db_path: Path = SQLITE_PATH) -> Iterator[sqlite3.Connection]:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(db_path))
    connection.row_factory = sqlite3.Row
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def init_db(db_path: Path = SQLITE_PATH) -> None:
    with connect(db_path) as db:
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS documents (
                path TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                ext TEXT NOT NULL,
                parent TEXT NOT NULL,
                size_bytes INTEGER NOT NULL DEFAULT 0,
                modified_at TEXT NOT NULL DEFAULT '',
                content TEXT NOT NULL DEFAULT '',
                snippet TEXT NOT NULL DEFAULT '',
                recommended_name TEXT NOT NULL DEFAULT '',
                recommended_folder TEXT NOT NULL DEFAULT '',
                summary TEXT NOT NULL DEFAULT '',
                confidence REAL NOT NULL DEFAULT 0,
                tags_json TEXT NOT NULL DEFAULT '[]',
                indexed_at TEXT NOT NULL
            )
            """
        )
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS file_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                path TEXT NOT NULL,
                event_type TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS app_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )


def set_setting(key: str, value: str, db_path: Path = SQLITE_PATH) -> None:
    init_db(db_path)
    with connect(db_path) as db:
        db.execute(
            """
            INSERT INTO app_settings (key, value, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET
                value = excluded.value,
                updated_at = excluded.updated_at
            """,
            (key, value, _utc_now()),
        )


def get_setting(key: str, db_path: Path = SQLITE_PATH) -> str:
    init_db(db_path)
    with connect(db_path) as db:
        row = db.execute(
            "SELECT value FROM app_settings WHERE key = ?",
            (key,),
        ).fetchone()
    return str(row["value"]) if row else ""


def upsert_document(item: dict[str, Any], db_path: Path = SQLITE_PATH) -> None:
    init_db(db_path)
    path = Path(item["path"]).expanduser()
    stat = path.stat() if path.exists() else None
    tags = item.get("tags", [])
    with connect(db_path) as db:
        db.execute(
            """
            INSERT INTO documents (
                path, name, ext, parent, size_bytes, modified_at, content, snippet,
                recommended_name, recommended_folder, summary, confidence, tags_json, indexed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(path) DO UPDATE SET
                name = excluded.name,
                ext = excluded.ext,
                parent = excluded.parent,
                size_bytes = excluded.size_bytes,
                modified_at = excluded.modified_at,
                content = excluded.content,
                snippet = excluded.snippet,
                recommended_name = COALESCE(NULLIF(excluded.recommended_name, ''), documents.recommended_name),
                recommended_folder = COALESCE(NULLIF(excluded.recommended_folder, ''), documents.recommended_folder),
                summary = COALESCE(NULLIF(excluded.summary, ''), documents.summary),
                confidence = CASE WHEN excluded.confidence > 0 THEN excluded.confidence ELSE documents.confidence END,
                tags_json = CASE WHEN excluded.tags_json != '[]' THEN excluded.tags_json ELSE documents.tags_json END,
                indexed_at = excluded.indexed_at
            """,
            (
                str(path),
                item.get("name") or path.name,
                (item.get("extension") or path.suffix).lstrip(".").upper(),
                str(path.parent),
                stat.st_size if stat else int(item.get("size_bytes", 0) or 0),
                datetime.fromtimestamp(stat.st_mtime).date().isoformat() if stat else item.get("modified_at", ""),
                item.get("content") or item.get("normalized_text") or "",
                item.get("snippet") or item.get("preview_text") or "",
                item.get("recommended_name", ""),
                item.get("recommended_folder", ""),
                item.get("summary", ""),
                float(item.get("confidence", 0) or 0),
                json.dumps(tags, ensure_ascii=False),
                _utc_now(),
            ),
        )


def record_event(path: str, event_type: str, db_path: Path = SQLITE_PATH) -> None:
    init_db(db_path)
    with connect(db_path) as db:
        db.execute(
            "INSERT INTO file_events (path, event_type, created_at) VALUES (?, ?, ?)",
            (str(Path(path).expanduser()), event_type, _utc_now()),
        )


def update_analysis(path: str, analysis: dict[str, Any], db_path: Path = SQLITE_PATH) -> None:
    init_db(db_path)
    with connect(db_path) as db:
        db.execute(
            """
            UPDATE documents
            SET recommended_name = ?, recommended_folder = ?, summary = ?,
                confidence = ?, tags_json = ?, indexed_at = ?
            WHERE path = ?
            """,
            (
                analysis.get("recommended_name", ""),
                analysis.get("recommended_folder", ""),
                analysis.get("summary", ""),
                float(analysis.get("confidence", 0) or 0),
                json.dumps(analysis.get("tags", []), ensure_ascii=False),
                _utc_now(),
                str(Path(path).expanduser()),
            ),
        )


def update_document_path(
    old_path: str,
    new_path: str,
    db_path: Path = SQLITE_PATH,
    clear_recommended_name: bool = False,
) -> None:
    init_db(db_path)
    path = Path(new_path).expanduser()
    stat = path.stat() if path.exists() else None
    with connect(db_path) as db:
        db.execute(
            """
            UPDATE documents
            SET path = ?, name = ?, ext = ?, parent = ?, size_bytes = ?,
                modified_at = ?, indexed_at = ?,
                recommended_name = CASE WHEN ? THEN '' ELSE recommended_name END
            WHERE path = ?
            """,
            (
                str(path),
                path.name,
                path.suffix.lstrip(".").upper(),
                str(path.parent),
                stat.st_size if stat else 0,
                datetime.fromtimestamp(stat.st_mtime).date().isoformat() if stat else "",
                _utc_now(),
                1 if clear_recommended_name else 0,
                str(Path(old_path).expanduser()),
            ),
        )


def delete_document(path: str, db_path: Path = SQLITE_PATH) -> None:
    init_db(db_path)
    with connect(db_path) as db:
        db.execute(
            "DELETE FROM documents WHERE path = ?",
            (str(Path(path).expanduser()),),
        )


def prune_documents_under_root(
    root_path: str,
    keep_paths: list[str],
    db_path: Path = SQLITE_PATH,
) -> list[str]:
    """Delete stale documents under a newly selected root that were not scanned this time."""
    init_db(db_path)
    root = Path(root_path).expanduser().resolve()
    keep = {str(Path(path).expanduser().resolve()) for path in keep_paths}
    deleted = []

    with connect(db_path) as db:
        rows = db.execute("SELECT path FROM documents").fetchall()
        for row in rows:
            stored = Path(row["path"]).expanduser()
            try:
                resolved = stored.resolve()
            except OSError:
                resolved = stored
            if str(resolved) in keep:
                continue
            if resolved.parent == root or root in resolved.parents:
                db.execute("DELETE FROM documents WHERE path = ?", (row["path"],))
                deleted.append(row["path"])
    return deleted


def get_document(path: str, db_path: Path = SQLITE_PATH) -> dict[str, Any] | None:
    init_db(db_path)
    with connect(db_path) as db:
        row = db.execute(
            "SELECT * FROM documents WHERE path = ?",
            (str(Path(path).expanduser()),),
        ).fetchone()
    return _row_to_dict(row) if row else None


def list_documents(limit: int = 100, db_path: Path = SQLITE_PATH) -> list[dict[str, Any]]:
    init_db(db_path)
    with connect(db_path) as db:
        rows = db.execute(
            "SELECT * FROM documents ORDER BY indexed_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [_row_to_dict(row) for row in rows]


def search_documents(query: str, limit: int = 10, db_path: Path = SQLITE_PATH) -> list[dict[str, Any]]:
    init_db(db_path)
    needle = f"%{query}%"
    with connect(db_path) as db:
        rows = db.execute(
            """
            SELECT * FROM documents
            WHERE name LIKE ? OR parent LIKE ? OR content LIKE ? OR snippet LIKE ?
            ORDER BY indexed_at DESC
            LIMIT ?
            """,
            (needle, needle, needle, needle, limit),
        ).fetchall()
    return [_row_to_dict(row) for row in rows]


def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    try:
        data["tags"] = json.loads(data.pop("tags_json", "[]"))
    except json.JSONDecodeError:
        data["tags"] = []
    return data
