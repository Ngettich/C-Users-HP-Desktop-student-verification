"""SQLite persistence for issued students and activity history."""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

_lock = threading.Lock()


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class Database:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with _lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS issued (
                    dataset_fp TEXT NOT NULL,
                    serial TEXT NOT NULL,
                    issued_by TEXT NOT NULL,
                    issued_at TEXT NOT NULL,
                    PRIMARY KEY (dataset_fp, serial)
                );

                CREATE TABLE IF NOT EXISTS history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts TEXT NOT NULL,
                    dataset_fp TEXT NOT NULL,
                    dataset_name TEXT NOT NULL,
                    officer TEXT NOT NULL,
                    serial TEXT NOT NULL,
                    event TEXT NOT NULL,
                    detail TEXT
                );
                """
            )
            conn.commit()

    def get_issued(self, dataset_fp: str, serial: str) -> Optional[dict[str, Any]]:
        with _lock, self._connect() as conn:
            row = conn.execute(
                "SELECT issued_by, issued_at FROM issued WHERE dataset_fp = ? AND serial = ?",
                (dataset_fp, serial),
            ).fetchone()
        if not row:
            return None
        return {"issued_by": row["issued_by"], "issued_at": row["issued_at"]}

    def record_issued(self, dataset_fp: str, serial: str, officer: str) -> None:
        ts = _utc_now_iso()
        with _lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO issued (dataset_fp, serial, issued_by, issued_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(dataset_fp, serial) DO NOTHING
                """,
                (dataset_fp, serial, officer, ts),
            )
            conn.commit()

    def append_history(
        self,
        *,
        dataset_fp: str,
        dataset_name: str,
        officer: str,
        serial: str,
        event: str,
        detail: Optional[dict[str, Any]] = None,
    ) -> None:
        with _lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO history (ts, dataset_fp, dataset_name, officer, serial, event, detail)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    _utc_now_iso(),
                    dataset_fp,
                    dataset_name,
                    officer,
                    serial,
                    event,
                    json.dumps(detail) if detail is not None else None,
                ),
            )
            conn.commit()

    def list_history(self, limit: int = 200) -> list[dict[str, Any]]:
        with _lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT ts, dataset_name, officer, serial, event, detail
                FROM history
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            item = {
                "ts": r["ts"],
                "dataset_name": r["dataset_name"],
                "officer": r["officer"],
                "serial": r["serial"],
                "event": r["event"],
            }
            if r["detail"]:
                try:
                    item["detail"] = json.loads(r["detail"])
                except json.JSONDecodeError:
                    item["detail"] = None
            else:
                item["detail"] = None
            out.append(item)
        return out
