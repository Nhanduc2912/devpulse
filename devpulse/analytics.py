"""Productivity analytics and summary metrics for DevPulse."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any

from devpulse.storage import Storage


@dataclass(frozen=True)
class DailyStats:
    """Aggregated productivity metrics for a single calendar day (UTC)."""

    date: str
    tasks_created: int
    tasks_completed: int
    focus_sessions: int
    focus_minutes: int
    notes_created: int
    snippets_created: int
    habit_checkins: int

    def to_dict(self) -> dict[str, Any]:
        """Serialize daily stats to a JSON-compatible dictionary."""
        return asdict(self)


@dataclass(frozen=True)
class WeeklyStats:
    """Aggregated 7-day productivity summary with per-day breakdown."""

    start_date: str
    end_date: str
    tasks_created: int
    tasks_completed: int
    focus_sessions: int
    focus_minutes: int
    notes_created: int
    snippets_created: int
    habit_checkins: int
    active_habits: int
    days: tuple[DailyStats, ...]

    def to_dict(self) -> dict[str, Any]:
        """Serialize weekly stats to a JSON-compatible dictionary."""
        return {
            "start_date": self.start_date,
            "end_date": self.end_date,
            "tasks_created": self.tasks_created,
            "tasks_completed": self.tasks_completed,
            "focus_sessions": self.focus_sessions,
            "focus_minutes": self.focus_minutes,
            "notes_created": self.notes_created,
            "snippets_created": self.snippets_created,
            "habit_checkins": self.habit_checkins,
            "active_habits": self.active_habits,
            "days": [day.to_dict() for day in self.days],
        }


def _resolve_date(raw_date: str | None) -> date:
    parsed = Storage._parse_iso_date(raw_date, field_name="date")
    if parsed is not None:
        return date.fromisoformat(parsed)
    return datetime.now(timezone.utc).date()


def _date_part(iso_timestamp: str | None) -> str | None:
    if not iso_timestamp or len(iso_timestamp) < 10:
        return None
    return iso_timestamp[:10]


def _collect_daily_buckets(
    storage: Storage, target_dates: set[str]
) -> dict[str, dict[str, int]]:
    buckets: dict[str, dict[str, int]] = {
        day_str: {
            "tasks_created": 0,
            "tasks_completed": 0,
            "focus_sessions": 0,
            "focus_minutes": 0,
            "notes_created": 0,
            "snippets_created": 0,
            "habit_checkins": 0,
        }
        for day_str in target_dates
    }

    for task in storage.list_tasks():
        created_day = _date_part(task.created_at)
        if created_day in buckets:
            buckets[created_day]["tasks_created"] += 1
        completed_day = _date_part(task.completed_at)
        if completed_day in buckets:
            buckets[completed_day]["tasks_completed"] += 1

    for session in storage.list_sessions(limit=100_000):
        if session.status != "completed":
            continue
        session_day = _date_part(session.ended_at or session.started_at)
        if session_day in buckets:
            buckets[session_day]["focus_sessions"] += 1
            buckets[session_day]["focus_minutes"] += session.duration_minutes

    for note in storage.list_notes():
        note_day = _date_part(note.created_at)
        if note_day in buckets:
            buckets[note_day]["notes_created"] += 1

    for snippet in storage.list_snippets():
        snippet_day = _date_part(snippet.created_at)
        if snippet_day in buckets:
            buckets[snippet_day]["snippets_created"] += 1

    for log in storage.list_habit_logs():
        if log.logged_date in buckets:
            buckets[log.logged_date]["habit_checkins"] += 1

    return buckets


def compute_daily_stats(
    storage: Storage, target_date: str | None = None
) -> DailyStats:
    """Compute productivity stats for a single date (default: today UTC)."""
    day_str = _resolve_date(target_date).isoformat()
    counts = _collect_daily_buckets(storage, {day_str})[day_str]
    return DailyStats(date=day_str, **counts)


def compute_weekly_stats(
    storage: Storage, end_date: str | None = None
) -> WeeklyStats:
    """Compute productivity stats across a 7-day window ending on end_date."""
    end = _resolve_date(end_date)
    start = end - timedelta(days=6)
    ordered_days = [(start + timedelta(days=offset)).isoformat() for offset in range(7)]
    buckets = _collect_daily_buckets(storage, set(ordered_days))
    daily_items = tuple(DailyStats(date=day_str, **buckets[day_str]) for day_str in ordered_days)

    return WeeklyStats(
        start_date=start.isoformat(),
        end_date=end.isoformat(),
        tasks_created=sum(d.tasks_created for d in daily_items),
        tasks_completed=sum(d.tasks_completed for d in daily_items),
        focus_sessions=sum(d.focus_sessions for d in daily_items),
        focus_minutes=sum(d.focus_minutes for d in daily_items),
        notes_created=sum(d.notes_created for d in daily_items),
        snippets_created=sum(d.snippets_created for d in daily_items),
        habit_checkins=sum(d.habit_checkins for d in daily_items),
        active_habits=len(storage.list_habits()),
        days=daily_items,
    )
