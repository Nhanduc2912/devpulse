"""SQLite storage layer for DevPulse."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator, TypeVar

_UNSET: Any = object()
_T = TypeVar("_T")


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

CREATE TABLE IF NOT EXISTS focus_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    label TEXT NOT NULL,
    task_id INTEGER,
    duration_minutes INTEGER NOT NULL,
    started_at TEXT NOT NULL,
    ended_at TEXT,
    status TEXT NOT NULL DEFAULT 'running',
    FOREIGN KEY (task_id) REFERENCES tasks(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    body TEXT NOT NULL DEFAULT '',
    tags TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS snippets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    language TEXT NOT NULL,
    code TEXT NOT NULL,
    tags TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS habits (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL COLLATE NOCASE UNIQUE,
    target_per_week INTEGER NOT NULL DEFAULT 7,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS habit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    habit_id INTEGER NOT NULL,
    logged_date TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(habit_id, logged_date),
    FOREIGN KEY (habit_id) REFERENCES habits(id) ON DELETE CASCADE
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


@dataclass(frozen=True)
class FocusSession:
    """Represents a Pomodoro or focus timer session."""

    id: int
    label: str
    duration_minutes: int
    started_at: str
    status: str
    ended_at: str | None = None
    task_id: int | None = None


@dataclass(frozen=True)
class Note:
    """Represents a quick developer note or journal entry."""

    id: int
    title: str
    body: str
    created_at: str
    tags: tuple[str, ...] = ()


@dataclass(frozen=True)
class Snippet:
    """Represents a reusable code snippet in the vault."""

    id: int
    title: str
    language: str
    code: str
    created_at: str
    tags: tuple[str, ...] = ()


@dataclass(frozen=True)
class Habit:
    """Represents a daily or weekly developer habit."""

    id: int
    name: str
    target_per_week: int
    created_at: str


@dataclass(frozen=True)
class HabitLog:
    """Represents a single check-in for a tracked habit."""

    id: int
    habit_id: int
    logged_date: str
    created_at: str


@dataclass(frozen=True)
class HabitStreak:
    """Computed streak summary for a habit."""

    habit: Habit
    current_streak: int
    longest_streak: int
    total_checkins: int
    checked_today: bool
    last_checked_date: str | None = None
    weekly_checkins: int = 0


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
        conn.execute("PRAGMA foreign_keys = ON")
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
    def _parse_iso_date(raw: str | None, field_name: str = "date") -> str | None:
        if raw is None:
            return None
        cleaned = raw.strip()
        if not cleaned:
            return None
        if len(cleaned) != 10:
            raise ValueError(f"Invalid {field_name} (expected YYYY-MM-DD): {raw}")
        try:
            date.fromisoformat(cleaned)
        except ValueError as exc:
            raise ValueError(
                f"Invalid {field_name} (expected YYYY-MM-DD): {raw}"
            ) from exc
        return cleaned

    @staticmethod
    def resolve_date(raw: str | None, field_name: str = "date") -> date:
        """Parse an optional ISO YYYY-MM-DD date or fall back to today (UTC)."""
        parsed = Storage._parse_iso_date(raw, field_name=field_name)
        if parsed is not None:
            return date.fromisoformat(parsed)
        return datetime.now(timezone.utc).date()

    @staticmethod
    def _validate_date_range(
        since: str | None, until: str | None
    ) -> tuple[str | None, str | None]:
        parsed_since = Storage._parse_iso_date(since, field_name="since date")
        parsed_until = Storage._parse_iso_date(until, field_name="until date")
        if parsed_since and parsed_until and parsed_since > parsed_until:
            raise ValueError("Start date (since) cannot be after end date (until).")
        return parsed_since, parsed_until

    @staticmethod
    def _append_date_range_filters(
        exact_filters: list[tuple[str, object]],
        date_expr: str,
        since: str | None,
        until: str | None,
    ) -> None:
        parsed_since, parsed_until = Storage._validate_date_range(since, until)
        if parsed_since is not None:
            exact_filters.append((f"{date_expr} >= ?", parsed_since))
        if parsed_until is not None:
            exact_filters.append((f"{date_expr} <= ?", parsed_until))

    @staticmethod
    def _append_created_date_range(
        exact_filters: list[tuple[str, object]],
        since: str | None,
        until: str | None,
    ) -> None:
        Storage._append_date_range_filters(
            exact_filters, "SUBSTR(created_at, 1, 10)", since, until
        )

    @staticmethod
    def _parse_due_date(due_date: str | None) -> str | None:
        return Storage._parse_iso_date(due_date, field_name="due date")

    @staticmethod
    def _validate_priority(priority: str) -> str:
        if priority not in {"low", "medium", "high"}:
            raise ValueError(f"Invalid priority: {priority}")
        return priority

    @staticmethod
    def _build_filtered_query(
        base_query: str,
        order_clause: str,
        *,
        exact_filters: Iterable[tuple[str, object]] = (),
        raw_conditions: Iterable[str] = (),
        tag: str | None = None,
        untagged: bool = False,
        search: str | None = None,
        search_columns: tuple[str, ...] = (),
    ) -> tuple[str, tuple[object, ...]]:
        if untagged and tag is not None and tag.strip():
            raise ValueError("Cannot combine tag and untagged filters.")

        conditions: list[str] = []
        params: list[object] = []

        for expr, value in exact_filters:
            conditions.append(expr)
            params.append(value)

        for expr in raw_conditions:
            conditions.append(expr)

        if untagged:
            conditions.append("tags = ?")
            params.append("")
        elif tag is not None and tag.strip():
            conditions.append("(',' || tags || ',') LIKE ?")
            params.append(f"%,{tag.strip().lower()},%")

        if search is not None and search.strip() and search_columns:
            needle = f"%{search.strip().lower()}%"
            like_group = " OR ".join(f"LOWER({col}) LIKE ?" for col in search_columns)
            conditions.append(f"({like_group})")
            params.extend([needle] * len(search_columns))

        query = base_query
        if conditions:
            query += " WHERE " + " AND ".join(conditions)
        query += " " + order_clause
        return query, tuple(params)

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
    def _validate_required_str(value: Any, field_label: str) -> str:
        cleaned = str(value).strip()
        if not cleaned:
            raise ValueError(f"{field_label} cannot be empty.")
        return cleaned

    @staticmethod
    def _validate_int_bounds(
        value: Any,
        message: str,
        *,
        min_value: int | None = None,
        max_value: int | None = None,
    ) -> int:
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(message)
        if min_value is not None and value < min_value:
            raise ValueError(message)
        if max_value is not None and value > max_value:
            raise ValueError(message)
        return value

    @staticmethod
    def _validate_positive_int(value: Any, message: str) -> int:
        return Storage._validate_int_bounds(value, message, min_value=1)

    @staticmethod
    def _validate_habit_target(value: Any) -> int:
        return Storage._validate_int_bounds(
            value,
            "Target per week must be between 1 and 7.",
            min_value=1,
            max_value=7,
        )

    @staticmethod
    def _resolve_sort_clause(sort_by: str, clauses: dict[str, str]) -> str:
        if sort_by not in clauses:
            raise ValueError(f"Invalid sort order: {sort_by}")
        return clauses[sort_by]

    @staticmethod
    def _resolve_required_str(value: Any, existing: str, field_label: str) -> str:
        if value is _UNSET:
            return existing
        return Storage._validate_required_str(value, field_label)

    @staticmethod
    def _resolve_tags_update(
        tags: Any, existing_tags: tuple[str, ...]
    ) -> tuple[tuple[str, ...], str]:
        if tags is _UNSET:
            return existing_tags, ",".join(existing_tags)
        return Storage._serialize_tags(tags)

    def _get_by_id(
        self,
        table: str,
        columns: str,
        row_id: int,
        mapper: Callable[[sqlite3.Row], _T],
    ) -> _T | None:
        with self._connect() as conn:
            row = conn.execute(
                f"SELECT {columns} FROM {table} WHERE id = ?",
                (row_id,),
            ).fetchone()
        return mapper(row) if row is not None else None

    def _fetch_all(
        self,
        query: str,
        params: Iterable[object],
        mapper: Callable[[sqlite3.Row], _T],
    ) -> list[_T]:
        with self._connect() as conn:
            rows = conn.execute(query, tuple(params)).fetchall()
        return [mapper(row) for row in rows]

    def _delete_by_id(self, table: str, row_id: int) -> bool:
        with self._connect() as conn:
            cursor = conn.execute(f"DELETE FROM {table} WHERE id = ?", (row_id,))
            return cursor.rowcount > 0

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
        cleaned = self._validate_required_str(title, "Task title")
        self._validate_priority(priority)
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
        return self._get_by_id(
            "tasks",
            "id, title, priority, status, tags, due_date, created_at, completed_at",
            task_id,
            self._row_to_task,
        )

    def list_tasks(
        self,
        status: str | None = None,
        tag: str | None = None,
        search: str | None = None,
        sort_by: str = "newest",
        overdue: bool = False,
        as_of: str | None = None,
        priority: str | None = None,
        due_within: int | None = None,
        untagged: bool = False,
        since: str | None = None,
        until: str | None = None,
        no_due: bool = False,
        due_today: bool = False,
        stale_days: int | None = None,
        completed_since: str | None = None,
        completed_until: str | None = None,
    ) -> list[Task]:
        """Return tasks filtered by status/priority/tag/untagged/search/dates/due/stale filters and sorted."""
        order_clauses = {
            "newest": "ORDER BY id DESC",
            "oldest": "ORDER BY id ASC",
            "priority": (
                "ORDER BY CASE priority "
                "WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END ASC, id DESC"
            ),
            "due": (
                "ORDER BY CASE WHEN due_date IS NULL THEN 1 ELSE 0 END ASC, "
                "due_date ASC, id DESC"
            ),
            "completed": (
                "ORDER BY CASE WHEN completed_at IS NULL THEN 1 ELSE 0 END ASC, "
                "completed_at DESC, id DESC"
            ),
            "title": "ORDER BY LOWER(title) ASC, id DESC",
        }
        order_clause = self._resolve_sort_clause(sort_by, order_clauses)
        if overdue and due_within is not None:
            raise ValueError("Cannot combine overdue and due_within filters.")
        if no_due and (overdue or due_within is not None):
            raise ValueError("Cannot combine no_due with overdue or due_within filters.")
        if due_today and (overdue or due_within is not None or no_due):
            raise ValueError(
                "Cannot combine due_today with overdue, due_within, or no_due filters."
            )
        if due_within is not None:
            self._validate_int_bounds(
                due_within,
                "due_within must be a non-negative integer.",
                min_value=0,
            )
        if stale_days is not None:
            self._validate_int_bounds(
                stale_days,
                "Stale threshold days must be between 1 and 365.",
                min_value=1,
                max_value=365,
            )
            if status == "done":
                raise ValueError("Cannot combine stale_days filter with status='done'.")
        parsed_cs, parsed_cu = self._validate_date_range(completed_since, completed_until)
        if parsed_cs is not None or parsed_cu is not None:
            if (
                status == "todo"
                or overdue
                or due_within is not None
                or due_today
                or stale_days is not None
            ):
                raise ValueError(
                    "Cannot combine completed date filters with open-task filters."
                )

        exact_filters: list[tuple[str, object]] = []
        raw_conditions: list[str] = []
        if status is not None:
            exact_filters.append(("status = ?", status))
        if priority is not None:
            exact_filters.append(("priority = ?", self._validate_priority(priority)))
        if no_due:
            raw_conditions.append("due_date IS NULL")
        self._append_created_date_range(exact_filters, since, until)
        if parsed_cs is not None or parsed_cu is not None:
            raw_conditions.append("completed_at IS NOT NULL")
            self._append_date_range_filters(
                exact_filters, "SUBSTR(completed_at, 1, 10)", parsed_cs, parsed_cu
            )
        if overdue or due_within is not None or due_today or stale_days is not None:
            ref_date = self.resolve_date(as_of, field_name="date")
            ref_day = ref_date.isoformat()
            if overdue or due_within is not None or due_today:
                exact_filters.append(("status != ?", "done"))
                raw_conditions.append("due_date IS NOT NULL")
                if overdue:
                    exact_filters.append(("due_date < ?", ref_day))
                elif due_today:
                    exact_filters.append(("due_date = ?", ref_day))
                else:
                    assert due_within is not None
                    end_day = (ref_date + timedelta(days=due_within)).isoformat()
                    exact_filters.append(("due_date >= ?", ref_day))
                    exact_filters.append(("due_date <= ?", end_day))
            if stale_days is not None:
                if not (overdue or due_within is not None or due_today):
                    exact_filters.append(("status != ?", "done"))
                stale_cutoff = (ref_date - timedelta(days=stale_days)).isoformat()
                exact_filters.append(("SUBSTR(created_at, 1, 10) <= ?", stale_cutoff))

        query, params = self._build_filtered_query(
            "SELECT id, title, priority, status, tags, due_date, created_at, completed_at FROM tasks",
            order_clause,
            exact_filters=exact_filters,
            raw_conditions=raw_conditions,
            tag=tag,
            untagged=untagged,
            search=search,
            search_columns=("title", "tags"),
        )

        return self._fetch_all(query, params, self._row_to_task)

    def complete_task(self, task_id: int) -> bool:
        """Mark a task as completed. Returns True if a row was updated."""
        completed_at = self._now_iso()
        with self._connect() as conn:
            cursor = conn.execute(
                "UPDATE tasks SET status = 'done', completed_at = ? WHERE id = ? AND status != 'done'",
                (completed_at, task_id),
            )
            return cursor.rowcount > 0

    def reopen_task(self, task_id: int) -> bool:
        """Reopen a completed task back to 'todo'. Returns True if updated."""
        with self._connect() as conn:
            cursor = conn.execute(
                "UPDATE tasks SET status = 'todo', completed_at = NULL WHERE id = ? AND status = 'done'",
                (task_id,),
            )
            return cursor.rowcount > 0

    def update_task(
        self,
        task_id: int,
        *,
        title: str | Any = _UNSET,
        priority: str | Any = _UNSET,
        tags: Iterable[str] | str | None | Any = _UNSET,
        due_date: str | None | Any = _UNSET,
    ) -> Task | None:
        """Update mutable fields on an existing task. Returns updated Task or None."""
        existing = self.get_task(task_id)
        if existing is None:
            return None

        new_title = self._resolve_required_str(title, existing.title, "Task title")

        if priority is _UNSET:
            new_priority = existing.priority
        else:
            new_priority = self._validate_priority(str(priority))

        new_tags, tags_str = self._resolve_tags_update(tags, existing.tags)

        if due_date is _UNSET:
            new_due = existing.due_date
        else:
            new_due = self._parse_due_date(due_date)

        with self._connect() as conn:
            conn.execute(
                "UPDATE tasks SET title = ?, priority = ?, tags = ?, due_date = ? WHERE id = ?",
                (new_title, new_priority, tags_str, new_due, task_id),
            )

        return Task(
            id=existing.id,
            title=new_title,
            priority=new_priority,
            status=existing.status,
            created_at=existing.created_at,
            completed_at=existing.completed_at,
            tags=new_tags,
            due_date=new_due,
        )

    def delete_task(self, task_id: int) -> bool:
        """Delete a task by ID. Returns True if a row was removed."""
        return self._delete_by_id("tasks", task_id)

    def clear_completed_tasks(self, before: str | None = None) -> int:
        """Delete completed tasks (optionally completed on/before YYYY-MM-DD) and return rows removed."""
        cutoff = self._parse_iso_date(before, field_name="before date")
        with self._connect() as conn:
            if cutoff is not None:
                cursor = conn.execute(
                    "DELETE FROM tasks WHERE status = 'done' AND SUBSTR(completed_at, 1, 10) <= ?",
                    (cutoff,),
                )
            else:
                cursor = conn.execute("DELETE FROM tasks WHERE status = 'done'")
            return int(cursor.rowcount)

    @staticmethod
    def _row_to_session(row: sqlite3.Row) -> FocusSession:
        return FocusSession(
            id=row["id"],
            label=row["label"],
            duration_minutes=row["duration_minutes"],
            started_at=row["started_at"],
            status=row["status"],
            ended_at=row["ended_at"],
            task_id=row["task_id"],
        )

    def _ensure_task_exists(self, task_id: int) -> None:
        if self.get_task(task_id) is None:
            raise ValueError(f"Task #{task_id} not found.")

    def _validate_session_inputs(
        self, label: str, duration_minutes: int, task_id: int | None
    ) -> str:
        cleaned = self._validate_required_str(label, "Session label")
        self._validate_positive_int(
            duration_minutes, "Duration must be a positive number of minutes."
        )
        if task_id is not None:
            self._ensure_task_exists(task_id)
        return cleaned

    def get_session(self, session_id: int) -> FocusSession | None:
        """Fetch a single focus session by ID, or None if it does not exist."""
        return self._get_by_id(
            "focus_sessions",
            "id, label, task_id, duration_minutes, started_at, ended_at, status",
            session_id,
            self._row_to_session,
        )

    def get_active_session(self) -> FocusSession | None:
        """Return the currently running focus session, if any."""
        with self._connect() as conn:
            row = conn.execute(
                (
                    "SELECT id, label, task_id, duration_minutes, started_at, ended_at, status "
                    "FROM focus_sessions WHERE status = 'running' ORDER BY id DESC LIMIT 1"
                )
            ).fetchone()
        return self._row_to_session(row) if row is not None else None

    def start_timer(
        self, label: str, duration_minutes: int = 25, task_id: int | None = None
    ) -> FocusSession:
        """Start a new running focus session."""
        cleaned = self._validate_session_inputs(label, duration_minutes, task_id)
        if self.get_active_session() is not None:
            raise ValueError("A focus session is already running. Stop it first.")
        started_at = self._now_iso()
        with self._connect() as conn:
            cursor = conn.execute(
                (
                    "INSERT INTO focus_sessions (label, task_id, duration_minutes, started_at, status) "
                    "VALUES (?, ?, ?, ?, 'running')"
                ),
                (cleaned, task_id, duration_minutes, started_at),
            )
            session_id = int(cursor.lastrowid)
        return FocusSession(
            id=session_id,
            label=cleaned,
            duration_minutes=duration_minutes,
            started_at=started_at,
            status="running",
            task_id=task_id,
        )

    def stop_timer(
        self, completed: bool = False, actual_minutes: int | None = None
    ) -> FocusSession | None:
        """Stop the currently running focus session, returning it or None if none active."""
        active = self.get_active_session()
        if active is None:
            return None
        if actual_minutes is not None:
            self._validate_positive_int(
                actual_minutes, "Duration must be a positive number of minutes."
            )
        duration = actual_minutes if actual_minutes is not None else active.duration_minutes
        status = "completed" if (completed or actual_minutes is not None) else "stopped"
        ended_at = self._now_iso()
        with self._connect() as conn:
            conn.execute(
                (
                    "UPDATE focus_sessions SET status = ?, ended_at = ?, duration_minutes = ? "
                    "WHERE id = ?"
                ),
                (status, ended_at, duration, active.id),
            )
        return FocusSession(
            id=active.id,
            label=active.label,
            duration_minutes=duration,
            started_at=active.started_at,
            status=status,
            ended_at=ended_at,
            task_id=active.task_id,
        )

    def log_session(
        self,
        label: str,
        duration_minutes: int,
        task_id: int | None = None,
        on_date: str | None = None,
    ) -> FocusSession:
        """Record a completed focus session directly, optionally on a specific date."""
        cleaned = self._validate_session_inputs(label, duration_minutes, task_id)
        parsed_date = self._parse_iso_date(on_date, field_name="session date")
        now = (
            f"{parsed_date}T12:00:00+00:00"
            if parsed_date is not None
            else self._now_iso()
        )
        with self._connect() as conn:
            cursor = conn.execute(
                (
                    "INSERT INTO focus_sessions "
                    "(label, task_id, duration_minutes, started_at, ended_at, status) "
                    "VALUES (?, ?, ?, ?, ?, 'completed')"
                ),
                (cleaned, task_id, duration_minutes, now, now),
            )
            session_id = int(cursor.lastrowid)
        return FocusSession(
            id=session_id,
            label=cleaned,
            duration_minutes=duration_minutes,
            started_at=now,
            status="completed",
            ended_at=now,
            task_id=task_id,
        )

    def list_sessions(
        self,
        limit: int = 20,
        *,
        status: str | None = None,
        task_id: int | None = None,
        unlinked: bool = False,
        search: str | None = None,
        since: str | None = None,
        until: str | None = None,
        sort_by: str = "newest",
        min_minutes: int | None = None,
        max_minutes: int | None = None,
    ) -> list[FocusSession]:
        """Return focus sessions sorted by newest, oldest, or longest duration."""
        self._validate_positive_int(limit, "Limit must be positive.")
        if min_minutes is not None:
            self._validate_positive_int(
                min_minutes, "Minimum minutes must be positive."
            )
        if max_minutes is not None:
            self._validate_positive_int(
                max_minutes, "Maximum minutes must be positive."
            )
        if (
            min_minutes is not None
            and max_minutes is not None
            and min_minutes > max_minutes
        ):
            raise ValueError("Minimum minutes cannot exceed maximum minutes.")
        if status is not None and status not in {"running", "completed", "stopped"}:
            raise ValueError(f"Invalid session status: {status}")
        if unlinked and task_id is not None:
            raise ValueError("Cannot combine task_id and unlinked filters.")
        order_clauses = {
            "newest": "ORDER BY id DESC LIMIT ?",
            "oldest": "ORDER BY id ASC LIMIT ?",
            "longest": "ORDER BY duration_minutes DESC, id DESC LIMIT ?",
        }
        order_clause = self._resolve_sort_clause(sort_by, order_clauses)

        exact_filters: list[tuple[str, object]] = []
        raw_conditions: list[str] = []
        if status is not None:
            exact_filters.append(("status = ?", status))
        if task_id is not None:
            exact_filters.append(("task_id = ?", task_id))
        if unlinked:
            raw_conditions.append("task_id IS NULL")
        if min_minutes is not None:
            exact_filters.append(("duration_minutes >= ?", min_minutes))
        if max_minutes is not None:
            exact_filters.append(("duration_minutes <= ?", max_minutes))
        self._append_date_range_filters(
            exact_filters, "SUBSTR(COALESCE(ended_at, started_at), 1, 10)", since, until
        )

        query, params = self._build_filtered_query(
            "SELECT id, label, task_id, duration_minutes, started_at, ended_at, status FROM focus_sessions",
            order_clause,
            exact_filters=exact_filters,
            raw_conditions=raw_conditions,
            search=search,
            search_columns=("label",),
        )
        return self._fetch_all(query, (*params, limit), self._row_to_session)

    def delete_session(self, session_id: int) -> bool:
        """Delete a focus session by ID. Returns True if removed."""
        return self._delete_by_id("focus_sessions", session_id)

    def clear_stopped_sessions(self) -> int:
        """Delete all stopped focus sessions and return the number of rows removed."""
        with self._connect() as conn:
            cursor = conn.execute("DELETE FROM focus_sessions WHERE status = 'stopped'")
            return int(cursor.rowcount)

    def update_session(
        self,
        session_id: int,
        *,
        label: str | Any = _UNSET,
        duration_minutes: int | Any = _UNSET,
        task_id: int | None | Any = _UNSET,
    ) -> FocusSession | None:
        """Update label, duration, or linked task on an existing focus session."""
        existing = self.get_session(session_id)
        if existing is None:
            return None

        new_label = self._resolve_required_str(label, existing.label, "Session label")

        if duration_minutes is _UNSET:
            new_duration = existing.duration_minutes
        else:
            new_duration = self._validate_positive_int(
                duration_minutes, "Duration must be a positive number of minutes."
            )

        if task_id is _UNSET:
            new_task_id = existing.task_id
        elif task_id is None:
            new_task_id = None
        else:
            if isinstance(task_id, bool) or not isinstance(task_id, int):
                raise ValueError("Task ID must be an integer or null.")
            self._ensure_task_exists(task_id)
            new_task_id = task_id

        with self._connect() as conn:
            conn.execute(
                "UPDATE focus_sessions SET label = ?, duration_minutes = ?, task_id = ? WHERE id = ?",
                (new_label, new_duration, new_task_id, session_id),
            )

        return FocusSession(
            id=existing.id,
            label=new_label,
            duration_minutes=new_duration,
            started_at=existing.started_at,
            status=existing.status,
            ended_at=existing.ended_at,
            task_id=new_task_id,
        )

    @staticmethod
    def _row_to_note(row: sqlite3.Row) -> Note:
        return Note(
            id=row["id"],
            title=row["title"],
            body=row["body"],
            created_at=row["created_at"],
            tags=Storage._deserialize_tags(row["tags"]),
        )

    def add_note(
        self, title: str, body: str = "", tags: Iterable[str] | str = ()
    ) -> Note:
        """Create and persist a quick note or journal entry."""
        cleaned_title = self._validate_required_str(title, "Note title")
        cleaned_body = body.strip()
        norm_tags, tags_str = self._serialize_tags(tags)
        created_at = self._now_iso()
        with self._connect() as conn:
            cursor = conn.execute(
                "INSERT INTO notes (title, body, tags, created_at) VALUES (?, ?, ?, ?)",
                (cleaned_title, cleaned_body, tags_str, created_at),
            )
            note_id = int(cursor.lastrowid)
        return Note(
            id=note_id,
            title=cleaned_title,
            body=cleaned_body,
            created_at=created_at,
            tags=norm_tags,
        )

    def list_notes(
        self,
        tag: str | None = None,
        search: str | None = None,
        *,
        untagged: bool = False,
        since: str | None = None,
        until: str | None = None,
        sort_by: str = "newest",
    ) -> list[Note]:
        """Return notes filtered by tag, untagged, search, or dates, and sorted."""
        order_clause = self._resolve_sort_clause(
            sort_by,
            {
                "newest": "ORDER BY id DESC",
                "oldest": "ORDER BY id ASC",
                "title": "ORDER BY LOWER(title) ASC, id DESC",
            },
        )
        exact_filters: list[tuple[str, object]] = []
        self._append_created_date_range(exact_filters, since, until)
        query, params = self._build_filtered_query(
            "SELECT id, title, body, tags, created_at FROM notes",
            order_clause,
            exact_filters=exact_filters,
            tag=tag,
            untagged=untagged,
            search=search,
            search_columns=("title", "body", "tags"),
        )

        return self._fetch_all(query, params, self._row_to_note)

    def get_note(self, note_id: int) -> Note | None:
        """Fetch a single note by ID."""
        return self._get_by_id(
            "notes",
            "id, title, body, tags, created_at",
            note_id,
            self._row_to_note,
        )

    def delete_note(self, note_id: int) -> bool:
        """Delete a note by ID. Returns True if removed."""
        return self._delete_by_id("notes", note_id)

    def update_note(
        self,
        note_id: int,
        *,
        title: str | Any = _UNSET,
        body: str | Any = _UNSET,
        tags: Iterable[str] | str | None | Any = _UNSET,
    ) -> Note | None:
        """Update title, body, or tags on an existing note."""
        existing = self.get_note(note_id)
        if existing is None:
            return None

        new_title = self._resolve_required_str(title, existing.title, "Note title")
        new_body = existing.body if body is _UNSET else str(body).strip()
        new_tags, tags_str = self._resolve_tags_update(tags, existing.tags)

        with self._connect() as conn:
            conn.execute(
                "UPDATE notes SET title = ?, body = ?, tags = ? WHERE id = ?",
                (new_title, new_body, tags_str, note_id),
            )

        return Note(
            id=existing.id,
            title=new_title,
            body=new_body,
            created_at=existing.created_at,
            tags=new_tags,
        )

    @staticmethod
    def _row_to_snippet(row: sqlite3.Row) -> Snippet:
        return Snippet(
            id=row["id"],
            title=row["title"],
            language=row["language"],
            code=row["code"],
            created_at=row["created_at"],
            tags=Storage._deserialize_tags(row["tags"]),
        )

    def add_snippet(
        self,
        title: str,
        language: str,
        code: str,
        tags: Iterable[str] | str = (),
    ) -> Snippet:
        """Create and persist a code snippet."""
        cleaned_title = self._validate_required_str(title, "Snippet title")
        cleaned_lang = self._validate_required_str(language, "Snippet language").lower()
        self._validate_required_str(code, "Snippet code")
        norm_tags, tags_str = self._serialize_tags(tags)
        created_at = self._now_iso()
        with self._connect() as conn:
            cursor = conn.execute(
                (
                    "INSERT INTO snippets (title, language, code, tags, created_at) "
                    "VALUES (?, ?, ?, ?, ?)"
                ),
                (cleaned_title, cleaned_lang, code, tags_str, created_at),
            )
            snippet_id = int(cursor.lastrowid)
        return Snippet(
            id=snippet_id,
            title=cleaned_title,
            language=cleaned_lang,
            code=code,
            created_at=created_at,
            tags=norm_tags,
        )

    def list_snippets(
        self,
        language: str | None = None,
        tag: str | None = None,
        search: str | None = None,
        *,
        untagged: bool = False,
        since: str | None = None,
        until: str | None = None,
        sort_by: str = "newest",
    ) -> list[Snippet]:
        """Return snippets filtered and sorted by newest, oldest, title, or language."""
        order_clause = self._resolve_sort_clause(
            sort_by,
            {
                "newest": "ORDER BY id DESC",
                "oldest": "ORDER BY id ASC",
                "title": "ORDER BY LOWER(title) ASC, id DESC",
                "language": "ORDER BY LOWER(language) ASC, LOWER(title) ASC, id DESC",
            },
        )
        exact_filters: list[tuple[str, object]] = []
        if language is not None and language.strip():
            exact_filters.append(("LOWER(language) = ?", language.strip().lower()))
        self._append_created_date_range(exact_filters, since, until)

        query, params = self._build_filtered_query(
            "SELECT id, title, language, code, tags, created_at FROM snippets",
            order_clause,
            exact_filters=exact_filters,
            tag=tag,
            untagged=untagged,
            search=search,
            search_columns=("title", "code", "tags"),
        )

        return self._fetch_all(query, params, self._row_to_snippet)

    def get_snippet(self, snippet_id: int) -> Snippet | None:
        """Fetch a snippet by ID."""
        return self._get_by_id(
            "snippets",
            "id, title, language, code, tags, created_at",
            snippet_id,
            self._row_to_snippet,
        )

    def delete_snippet(self, snippet_id: int) -> bool:
        """Delete a snippet by ID. Returns True if removed."""
        return self._delete_by_id("snippets", snippet_id)

    def update_snippet(
        self,
        snippet_id: int,
        *,
        title: str | Any = _UNSET,
        language: str | Any = _UNSET,
        code: str | Any = _UNSET,
        tags: Iterable[str] | str | None | Any = _UNSET,
    ) -> Snippet | None:
        """Update mutable fields on an existing snippet."""
        existing = self.get_snippet(snippet_id)
        if existing is None:
            return None

        new_title = self._resolve_required_str(title, existing.title, "Snippet title")

        if language is _UNSET:
            new_lang = existing.language
        else:
            new_lang = self._validate_required_str(language, "Snippet language").lower()

        if code is _UNSET:
            new_code = existing.code
        else:
            new_code = str(code)
            self._validate_required_str(new_code, "Snippet code")

        new_tags, tags_str = self._resolve_tags_update(tags, existing.tags)

        with self._connect() as conn:
            conn.execute(
                "UPDATE snippets SET title = ?, language = ?, code = ?, tags = ? WHERE id = ?",
                (new_title, new_lang, new_code, tags_str, snippet_id),
            )

        return Snippet(
            id=existing.id,
            title=new_title,
            language=new_lang,
            code=new_code,
            created_at=existing.created_at,
            tags=new_tags,
        )

    def count_snippets_by_language(self) -> list[tuple[str, int]]:
        """Return (language, count) pairs ordered by count descending."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT language, COUNT(*) AS cnt FROM snippets GROUP BY language "
                "ORDER BY cnt DESC, language ASC"
            ).fetchall()
        return [(row["language"], int(row["cnt"])) for row in rows]

    TAGGED_TABLES = ("tasks", "notes", "snippets")

    def count_tags(self, entity: str = "all") -> list[tuple[str, int]]:
        """Return (tag, count) pairs across tasks, notes, and/or snippets."""
        entity_tables = {
            "tasks": ("tasks",),
            "notes": ("notes",),
            "snippets": ("snippets",),
            "all": self.TAGGED_TABLES,
        }
        tables = entity_tables.get(entity)
        if tables is None:
            raise ValueError(f"Unsupported tag entity: {entity}")
        counts: dict[str, int] = {}
        with self._connect() as conn:
            for table in tables:
                rows = conn.execute(
                    f"SELECT tags FROM {table} WHERE tags != ''"
                ).fetchall()
                for row in rows:
                    for tag in self._deserialize_tags(row["tags"]):
                        counts[tag] = counts.get(tag, 0) + 1
        return sorted(counts.items(), key=lambda item: (-item[1], item[0]))

    def _rewrite_tag_across_tables(
        self,
        source_tag: str,
        transform: Callable[[tuple[str, ...]], Iterable[str]],
    ) -> dict[str, int]:
        counts = {table: 0 for table in self.TAGGED_TABLES}
        pattern = f"%,{source_tag},%"
        with self._connect() as conn:
            for table in self.TAGGED_TABLES:
                rows = conn.execute(
                    f"SELECT id, tags FROM {table} WHERE (',' || tags || ',') LIKE ?",
                    (pattern,),
                ).fetchall()
                for row in rows:
                    existing = self._deserialize_tags(row["tags"])
                    _, updated_str = self._serialize_tags(transform(existing))
                    conn.execute(
                        f"UPDATE {table} SET tags = ? WHERE id = ?",
                        (updated_str, row["id"]),
                    )
                    counts[table] += 1
        return {**counts, "total": sum(counts.values())}

    def rename_tag(self, old_tag: str, new_tag: str) -> dict[str, int]:
        """Rename a tag across tasks, notes, and snippets, deduplicating collisions."""
        source = self._validate_required_str(old_tag, "Old tag").lower()
        target = self._validate_required_str(new_tag, "New tag").lower()
        if "," in source or "," in target:
            raise ValueError("Tag names cannot contain commas.")
        if source == target:
            raise ValueError("New tag must be different from old tag.")

        return self._rewrite_tag_across_tables(
            source,
            lambda existing: (target if tag == source else tag for tag in existing),
        )

    def remove_tag(self, tag: str) -> dict[str, int]:
        """Remove a tag from all tasks, notes, and snippets."""
        source = self._validate_required_str(tag, "Tag").lower()
        if "," in source:
            raise ValueError("Tag names cannot contain commas.")

        return self._rewrite_tag_across_tables(
            source,
            lambda existing: (item for item in existing if item != source),
        )

    def search_workspace(
        self, query: str, entity: str = "all"
    ) -> dict[str, list[Any]]:
        """Search tasks, notes, snippets, and habits by case-insensitive substring."""
        cleaned = self._validate_required_str(query, "Search query")
        valid_entities = {"all", "tasks", "notes", "snippets", "habits"}
        if entity not in valid_entities:
            raise ValueError(f"Unsupported search entity: {entity}")

        habits: list[Habit] = []
        if entity in {"all", "habits"}:
            needle = f"%{cleaned.lower()}%"
            habits = self._fetch_all(
                "SELECT id, name, target_per_week, created_at FROM habits "
                "WHERE LOWER(name) LIKE ? ORDER BY id ASC",
                (needle,),
                self._row_to_habit,
            )

        return {
            "tasks": self.list_tasks(search=cleaned) if entity in {"all", "tasks"} else [],
            "notes": self.list_notes(search=cleaned) if entity in {"all", "notes"} else [],
            "snippets": (
                self.list_snippets(search=cleaned) if entity in {"all", "snippets"} else []
            ),
            "habits": habits,
        }

    @staticmethod
    def _row_to_habit(row: sqlite3.Row) -> Habit:
        return Habit(
            id=row["id"],
            name=row["name"],
            target_per_week=row["target_per_week"],
            created_at=row["created_at"],
        )

    @staticmethod
    def _row_to_habit_log(row: sqlite3.Row) -> HabitLog:
        return HabitLog(
            id=row["id"],
            habit_id=row["habit_id"],
            logged_date=row["logged_date"],
            created_at=row["created_at"],
        )

    def add_habit(self, name: str, target_per_week: int = 7) -> Habit:
        """Create and persist a tracked habit."""
        cleaned = self._validate_required_str(name, "Habit name")
        validated_target = self._validate_habit_target(target_per_week)
        created_at = self._now_iso()
        try:
            with self._connect() as conn:
                cursor = conn.execute(
                    "INSERT INTO habits (name, target_per_week, created_at) VALUES (?, ?, ?)",
                    (cleaned, validated_target, created_at),
                )
                habit_id = int(cursor.lastrowid)
        except sqlite3.IntegrityError as exc:
            raise ValueError(f"Habit '{cleaned}' already exists.") from exc
        return Habit(
            id=habit_id,
            name=cleaned,
            target_per_week=validated_target,
            created_at=created_at,
        )

    def get_habit(self, habit_id: int) -> Habit | None:
        """Fetch a single habit by ID."""
        return self._get_by_id(
            "habits",
            "id, name, target_per_week, created_at",
            habit_id,
            self._row_to_habit,
        )

    def list_habits(
        self, *, search: str | None = None, sort_by: str = "id"
    ) -> list[Habit]:
        """Return tracked habits filtered by search and sorted by id, newest, name, or target."""
        order_clause = self._resolve_sort_clause(
            sort_by,
            {
                "id": "ORDER BY id ASC",
                "newest": "ORDER BY id DESC",
                "name": "ORDER BY LOWER(name) ASC, id ASC",
                "target": "ORDER BY target_per_week DESC, LOWER(name) ASC, id ASC",
            },
        )
        query, params = self._build_filtered_query(
            "SELECT id, name, target_per_week, created_at FROM habits",
            order_clause,
            search=search,
            search_columns=("name",),
        )
        return self._fetch_all(query, params, self._row_to_habit)

    def delete_habit(self, habit_id: int) -> bool:
        """Delete a habit and its check-in logs. Returns True if removed."""
        return self._delete_by_id("habits", habit_id)

    def update_habit(
        self,
        habit_id: int,
        *,
        name: str | Any = _UNSET,
        target_per_week: int | Any = _UNSET,
    ) -> Habit | None:
        """Update name or weekly target on an existing habit."""
        existing = self.get_habit(habit_id)
        if existing is None:
            return None

        new_name = self._resolve_required_str(name, existing.name, "Habit name")

        if target_per_week is _UNSET:
            new_target = existing.target_per_week
        else:
            new_target = self._validate_habit_target(target_per_week)

        try:
            with self._connect() as conn:
                conn.execute(
                    "UPDATE habits SET name = ?, target_per_week = ? WHERE id = ?",
                    (new_name, new_target, habit_id),
                )
        except sqlite3.IntegrityError as exc:
            raise ValueError(f"Habit '{new_name}' already exists.") from exc

        return Habit(
            id=existing.id,
            name=new_name,
            target_per_week=new_target,
            created_at=existing.created_at,
        )

    def _prepare_habit_check(self, habit_id: int, on_date: str | None) -> str:
        if self.get_habit(habit_id) is None:
            raise ValueError(f"Habit #{habit_id} not found.")
        return self.resolve_date(on_date, field_name="check-in date").isoformat()

    @staticmethod
    def _insert_habit_log(
        conn: sqlite3.Connection, habit_id: int, check_date: str, created_at: str
    ) -> bool:
        cursor = conn.execute(
            (
                "INSERT OR IGNORE INTO habit_logs (habit_id, logged_date, created_at) "
                "VALUES (?, ?, ?)"
            ),
            (habit_id, check_date, created_at),
        )
        return cursor.rowcount > 0

    def check_habit(self, habit_id: int, on_date: str | None = None) -> tuple[bool, str]:
        """Record a habit check-in for a date (default: today UTC). Returns (created, date)."""
        check_date = self._prepare_habit_check(habit_id, on_date)
        created_at = self._now_iso()
        with self._connect() as conn:
            created = self._insert_habit_log(conn, habit_id, check_date, created_at)
        return created, check_date

    def check_all_habits(self, on_date: str | None = None) -> tuple[int, str]:
        """Record check-ins for all habits not yet checked on date. Returns (checked_count, date)."""
        check_date = self.resolve_date(on_date, field_name="check-in date").isoformat()
        habits = self.list_habits()
        if not habits:
            return 0, check_date
        created_at = self._now_iso()
        checked = 0
        with self._connect() as conn:
            for habit in habits:
                if self._insert_habit_log(conn, habit.id, check_date, created_at):
                    checked += 1
        return checked, check_date

    def uncheck_habit(self, habit_id: int, on_date: str | None = None) -> tuple[bool, str]:
        """Remove a habit check-in for a date (default: today UTC). Returns (removed, date)."""
        check_date = self._prepare_habit_check(habit_id, on_date)
        with self._connect() as conn:
            cursor = conn.execute(
                "DELETE FROM habit_logs WHERE habit_id = ? AND logged_date = ?",
                (habit_id, check_date),
            )
            removed = cursor.rowcount > 0
        return removed, check_date

    def uncheck_all_habits(self, on_date: str | None = None) -> tuple[int, str]:
        """Remove check-ins for all habits on a date. Returns (removed_count, date)."""
        check_date = self.resolve_date(on_date, field_name="check-in date").isoformat()
        with self._connect() as conn:
            cursor = conn.execute(
                "DELETE FROM habit_logs WHERE logged_date = ?",
                (check_date,),
            )
            removed = int(cursor.rowcount)
        return removed, check_date

    def list_habit_logs(
        self,
        habit_id: int | None = None,
        limit: int | None = None,
        *,
        since: str | None = None,
        until: str | None = None,
    ) -> list[HabitLog]:
        """Return habit check-in logs ordered newest date first."""
        if limit is not None:
            self._validate_positive_int(limit, "Limit must be positive.")
        exact_filters: list[tuple[str, object]] = []
        if habit_id is not None:
            exact_filters.append(("habit_id = ?", habit_id))
        self._append_date_range_filters(exact_filters, "logged_date", since, until)

        order_clause = "ORDER BY logged_date DESC, id DESC"
        if limit is not None:
            order_clause += " LIMIT ?"
        query, params = self._build_filtered_query(
            "SELECT id, habit_id, logged_date, created_at FROM habit_logs",
            order_clause,
            exact_filters=exact_filters,
        )
        exec_params = (*params, limit) if limit is not None else params
        return self._fetch_all(query, exec_params, self._row_to_habit_log)

    @staticmethod
    def _compute_habit_streak(
        habit: Habit, logged_dates: Iterable[str], ref_date: date
    ) -> HabitStreak:
        parsed_dates = sorted(
            {date.fromisoformat(d) for d in logged_dates if date.fromisoformat(d) <= ref_date}
        )
        date_set = set(parsed_dates)
        checked_today = ref_date in date_set

        longest_streak = 0
        run = 0
        prev: date | None = None
        for d in parsed_dates:
            if prev is not None and (d - prev) == timedelta(days=1):
                run += 1
            else:
                run = 1
            if run > longest_streak:
                longest_streak = run
            prev = d

        current_streak = 0
        cursor: date | None = None
        if ref_date in date_set:
            cursor = ref_date
        elif (ref_date - timedelta(days=1)) in date_set:
            cursor = ref_date - timedelta(days=1)

        while cursor is not None and cursor in date_set:
            current_streak += 1
            cursor -= timedelta(days=1)

        week_start = ref_date - timedelta(days=6)
        weekly_checkins = sum(1 for d in parsed_dates if week_start <= d <= ref_date)

        return HabitStreak(
            habit=habit,
            current_streak=current_streak,
            longest_streak=longest_streak,
            total_checkins=len(parsed_dates),
            checked_today=checked_today,
            last_checked_date=parsed_dates[-1].isoformat() if parsed_dates else None,
            weekly_checkins=weekly_checkins,
        )

    def get_habit_streak(self, habit_id: int, as_of: str | None = None) -> HabitStreak:
        """Compute current and longest streak metrics for a single habit."""
        habit = self.get_habit(habit_id)
        if habit is None:
            raise ValueError(f"Habit #{habit_id} not found.")
        ref_date = self.resolve_date(as_of, field_name="date")
        logs = self.list_habit_logs(habit_id=habit_id)
        return self._compute_habit_streak(habit, (log.logged_date for log in logs), ref_date)

    def list_habit_streaks(
        self,
        as_of: str | None = None,
        *,
        pending_only: bool = False,
        search: str | None = None,
        sort_by: str = "id",
    ) -> list[HabitStreak]:
        """Compute streak metrics for tracked habits with optional pending, search, and sort."""
        ref_date = self.resolve_date(as_of, field_name="date")
        habit_sort = "id" if sort_by == "streak" else sort_by
        habits = self.list_habits(search=search, sort_by=habit_sort)
        if not habits:
            return []
        logs = self.list_habit_logs()
        by_habit: dict[int, list[str]] = {}
        for log in logs:
            by_habit.setdefault(log.habit_id, []).append(log.logged_date)
        streaks = [
            self._compute_habit_streak(habit, by_habit.get(habit.id, ()), ref_date)
            for habit in habits
        ]
        if pending_only:
            streaks = [item for item in streaks if not item.checked_today]
        if sort_by == "streak":
            streaks.sort(
                key=lambda item: (
                    -item.current_streak,
                    -item.longest_streak,
                    item.habit.id,
                )
            )
        return streaks
