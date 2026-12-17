"""SQLite storage layer for DevPulse."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Iterable, Iterator


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    priority TEXT NOT NULL DEFAULT 'medium',
    status TEXT NOT NULL DEFAULT 'todo',
    tags TEXT NOT NULL DEFAULT '',
    due_date TEXT,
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
    tags: tuple[str, ...] = ()
    due_date: str | None = None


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
            cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(tasks)").fetchall()
            }
            if "tags" not in cols:
                conn.execute(
                    "ALTER TABLE tasks ADD COLUMN tags TEXT NOT NULL DEFAULT ''"
                )
            if "due_date" not in cols:
                conn.execute("ALTER TABLE tasks ADD COLUMN due_date TEXT")

    @staticmethod
    def _now_iso() -> str:
        return datetime.now(timezone.utc).isoformat(timespec="seconds")

    @staticmethod
    def _normalize_tags(tags: Iterable[str] | str | None) -> tuple[str, ...]:
        if tags is None:
            return ()
        raw_items = tags.split(",") if isinstance(tags, str) else tags
        seen: set[str] = set()
        result: list[str] = []
        for item in raw_items:
            cleaned = item.strip().lower()
            if cleaned and cleaned not in seen:
                seen.add(cleaned)
                result.append(cleaned)
        return tuple(result)

    @staticmethod
    def _parse_due_date(due_date: str | None) -> str | None:
        if due_date is None:
            return None
        cleaned = due_date.strip()
        if not cleaned:
            return None
        if len(cleaned) != 10:
            raise ValueError(f"Invalid due date (expected YYYY-MM-DD): {due_date}")
        try:
            date.fromisoformat(cleaned)
        except ValueError as exc:
            raise ValueError(
                f"Invalid due date (expected YYYY-MM-DD): {due_date}"
            ) from exc
        return cleaned

    @staticmethod
    def _serialize_tags(tags: Iterable[str] | str | None) -> tuple[tuple[str, ...], str]:
        norm_tags = Storage._normalize_tags(tags)
        return norm_tags, ",".join(norm_tags)

    @staticmethod
    def _deserialize_tags(raw: str | None) -> tuple[str, ...]:
        if not raw:
            return ()
        return tuple(tag for tag in raw.split(",") if tag)

    @staticmethod
    def _row_to_task(row: sqlite3.Row) -> Task:
        return Task(
            id=row["id"],
            title=row["title"],
            priority=row["priority"],
            status=row["status"],
            created_at=row["created_at"],
            completed_at=row["completed_at"],
            tags=Storage._deserialize_tags(row["tags"]),
            due_date=row["due_date"],
        )

    def add_task(
        self,
        title: str,
        priority: str = "medium",
        tags: Iterable[str] | str = (),
        due_date: str | None = None,
    ) -> Task:
        """Create and persist a new task."""
        cleaned = title.strip()
        if not cleaned:
            raise ValueError("Task title cannot be empty.")
        if priority not in {"low", "medium", "high"}:
            raise ValueError(f"Invalid priority: {priority}")
        norm_tags, tags_str = self._serialize_tags(tags)
        parsed_due = self._parse_due_date(due_date)
        created_at = self._now_iso()
        with self._connect() as conn:
            cursor = conn.execute(
                (
                    "INSERT INTO tasks (title, priority, status, tags, due_date, created_at) "
                    "VALUES (?, ?, 'todo', ?, ?, ?)"
                ),
                (cleaned, priority, tags_str, parsed_due, created_at),
            )
            task_id = int(cursor.lastrowid)
        return Task(
            id=task_id,
            title=cleaned,
            priority=priority,
            status="todo",
            created_at=created_at,
            tags=norm_tags,
            due_date=parsed_due,
        )

    def get_task(self, task_id: int) -> Task | None:
        """Fetch a single task by ID, or None if it does not exist."""
        with self._connect() as conn:
            row = conn.execute(
                (
                    "SELECT id, title, priority, status, tags, due_date, created_at, completed_at "
                    "FROM tasks WHERE id = ?"
                ),
                (task_id,),
            ).fetchone()
        return self._row_to_task(row) if row is not None else None

    def list_tasks(
        self,
        status: str | None = None,
        tag: str | None = None,
        search: str | None = None,
        sort_by: str = "newest",
    ) -> list[Task]:
        """Return tasks filtered by status/tag/search and sorted by the requested order."""
        order_clauses = {
            "newest": "ORDER BY id DESC",
            "priority": (
                "ORDER BY CASE priority "
                "WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END ASC, id DESC"
            ),
            "due": (
                "ORDER BY CASE WHEN due_date IS NULL THEN 1 ELSE 0 END ASC, "
                "due_date ASC, id DESC"
            ),
        }
        if sort_by not in order_clauses:
            raise ValueError(f"Invalid sort order: {sort_by}")

        query = (
            "SELECT id, title, priority, status, tags, due_date, created_at, completed_at "
            "FROM tasks"
        )
        conditions: list[str] = []
        params: list[object] = []

        if status is not None:
            conditions.append("status = ?")
            params.append(status)
        if tag is not None and tag.strip():
            conditions.append("(',' || tags || ',') LIKE ?")
            params.append(f"%,{tag.strip().lower()},%")
        if search is not None and search.strip():
            needle = f"%{search.strip().lower()}%"
            conditions.append("(LOWER(title) LIKE ? OR LOWER(tags) LIKE ?)")
            params.extend([needle, needle])

        if conditions:
            query += " WHERE " + " AND ".join(conditions)
        query += " " + order_clauses[sort_by]

        with self._connect() as conn:
            rows = conn.execute(query, tuple(params)).fetchall()
        return [self._row_to_task(row) for row in rows]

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
