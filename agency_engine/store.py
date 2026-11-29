"""SQLite event store for resumable and auditable orchestration state."""

from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path
from typing import Any

from .runtime import RunEvent


class SQLiteRunStore:
    """Small SQLite-backed run/event store using WAL and parameterized SQL."""

    def __init__(self, path: str | Path) -> None:
        self.path = str(path)
        self._lock = threading.RLock()
        self._connection = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self._connection.row_factory = sqlite3.Row
        with self._lock:
            self._connection.execute("PRAGMA journal_mode=WAL")
            self._connection.execute("PRAGMA foreign_keys=ON")
            self._connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS runs (
                    run_id TEXT PRIMARY KEY,
                    request TEXT NOT NULL,
                    status TEXT NOT NULL,
                    started_at TEXT NOT NULL,
                    finished_at TEXT
                );
                CREATE TABLE IF NOT EXISTS events (
                    run_id TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
                    sequence INTEGER NOT NULL,
                    timestamp TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    stage TEXT NOT NULL,
                    agent_slug TEXT,
                    iteration INTEGER NOT NULL,
                    message TEXT NOT NULL,
                    data_json TEXT NOT NULL,
                    PRIMARY KEY (run_id, sequence)
                );
                CREATE INDEX IF NOT EXISTS idx_events_run_stage ON events(run_id, stage, sequence);
                """
            )

    def create_run(self, run_id: str, request: str, started_at: str) -> None:
        with self._lock:
            self._connection.execute(
                "INSERT INTO runs(run_id, request, status, started_at) VALUES (?, ?, 'running', ?)",
                (run_id, request, started_at),
            )

    def append(self, event: RunEvent) -> None:
        with self._lock:
            self._connection.execute(
                """INSERT INTO events(run_id, sequence, timestamp, event_type, stage,
                   agent_slug, iteration, message, data_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    event.run_id, event.sequence, event.timestamp, event.event_type, event.stage,
                    event.agent_slug, event.iteration, event.message,
                    json.dumps(dict(event.data), ensure_ascii=False, sort_keys=True),
                ),
            )
            if event.event_type in {"run_completed", "run_failed", "run_cancelled"}:
                final_status = {
                    "run_completed": "completed",
                    "run_failed": "failed",
                    "run_cancelled": "cancelled",
                }[event.event_type]
                self._connection.execute(
                    "UPDATE runs SET status=?, finished_at=? WHERE run_id=?",
                    (final_status, event.timestamp, event.run_id),
                )

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._connection.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
            return dict(row) if row else None

    def list_events(self, run_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT * FROM events WHERE run_id=? ORDER BY sequence", (run_id,)
            ).fetchall()
            result = []
            for row in rows:
                item = dict(row)
                item["data"] = json.loads(item.pop("data_json"))
                result.append(item)
            return result

    def close(self) -> None:
        with self._lock:
            self._connection.close()
