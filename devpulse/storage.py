"""SQLite storage layer for DevPulse."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    priority TEXT NOT NULL DEFAULT 'medium',
    status TEXT NOT NULL DEFAULT 'todo',
    created_at TEXT NOT NULL,
    completed_at TEXT
);
"""


@dataclass(frozen=True)
class Task:
    """Represents a tracked developer task."""

    id: int
    title: str
    priority: str
    status: str
    created_at: str
    completed_at: str | None = None


class Storage:
    """Manages SQLite persistence for DevPulse."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(SCHEMA_SQL)

    @staticmethod
    def _now_iso() -> str:
        return datetime.now(timezone.utc).isoformat(timespec="seconds")

    def add_task(self, title: str, priority: str = "medium") -> Task:
        """Create and persist a new task."""
        cleaned = title.strip()
        if not cleaned:
            raise ValueError("Task title cannot be empty.")
        if priority not in {"low", "medium", "high"}:
            raise ValueError(f"Invalid priority: {priority}")
        created_at = self._now_iso()
        with self._connect() as conn:
            cursor = conn.execute(
                "INSERT INTO tasks (title, priority, status, created_at) VALUES (?, ?, 'todo', ?)",
                (cleaned, priority, created_at),
            )
            task_id = int(cursor.lastrowid)
        return Task(
            id=task_id,
            title=cleaned,
            priority=priority,
            status="todo",
            created_at=created_at,
        )

    def list_tasks(self, status: str | None = None) -> list[Task]:
        """Return tasks ordered by newest first, optionally filtered by status."""
        query = "SELECT id, title, priority, status, created_at, completed_at FROM tasks"
        params: tuple[object, ...] = ()
        if status is not None:
            query += " WHERE status = ?"
            params = (status,)
        query += " ORDER BY id DESC"
        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [
            Task(
                id=row["id"],
                title=row["title"],
                priority=row["priority"],
                status=row["status"],
                created_at=row["created_at"],
                completed_at=row["completed_at"],
            )
            for row in rows
        ]

    def complete_task(self, task_id: int) -> bool:
        """Mark a task as completed. Returns True if a row was updated."""
        completed_at = self._now_iso()
        with self._connect() as conn:
            cursor = conn.execute(
                "UPDATE tasks SET status = 'done', completed_at = ? WHERE id = ? AND status != 'done'",
                (completed_at, task_id),
            )
            return cursor.rowcount > 0

    def delete_task(self, task_id: int) -> bool:
        """Delete a task by ID. Returns True if a row was removed."""
        with self._connect() as conn:
            cursor = conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
            return cursor.rowcount > 0
