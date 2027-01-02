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
        return _series_to_dict(self)


@dataclass(frozen=True)
class TrendStats:
    """Aggregated multi-day productivity trend series."""

    window_days: int
    start_date: str
    end_date: str
    tasks_created: int
    tasks_completed: int
    focus_sessions: int
    focus_minutes: int
    notes_created: int
    snippets_created: int
    habit_checkins: int
    days: tuple[DailyStats, ...]

    def to_dict(self) -> dict[str, Any]:
        """Serialize trend stats to a JSON-compatible dictionary."""
        return _series_to_dict(self)


@dataclass(frozen=True)
class TaskFocusSummary:
    """Aggregated completed focus time grouped by linked task."""

    task_id: int | None
    title: str
    sessions: int
    minutes: int

    def to_dict(self) -> dict[str, Any]:
        """Serialize task focus summary to a JSON-compatible dictionary."""
        return asdict(self)


@dataclass(frozen=True)
class TagFocusSummary:
    """Aggregated completed focus time grouped by linked task tag."""

    tag: str
    sessions: int
    minutes: int

    def to_dict(self) -> dict[str, Any]:
        """Serialize tag focus summary to a JSON-compatible dictionary."""
        return asdict(self)


@dataclass(frozen=True)
class PriorityBreakdown:
    """Task status and overdue counts grouped by priority level."""

    priority: str
    total: int
    open: int
    done: int
    overdue: int

    def to_dict(self) -> dict[str, Any]:
        """Serialize priority breakdown to a JSON-compatible dictionary."""
        return asdict(self)


@dataclass(frozen=True)
class HabitProgress:
    """Weekly goal adherence and streak progress for a tracked habit."""

    habit_id: int
    name: str
    target_per_week: int
    weekly_checkins: int
    remaining: int
    completion_pct: float
    on_track: bool
    current_streak: int
    longest_streak: int
    checked_today: bool

    def to_dict(self) -> dict[str, Any]:
        """Serialize habit progress to a JSON-compatible dictionary."""
        return asdict(self)


@dataclass(frozen=True)
class TagActivitySummary:
    """Cross-entity item counts and focus minutes aggregated by tag."""

    tag: str
    tasks_open: int
    tasks_done: int
    notes: int
    snippets: int
    focus_minutes: int
    total_items: int

    def to_dict(self) -> dict[str, Any]:
        """Serialize tag activity summary to a JSON-compatible dictionary."""
        return asdict(self)


@dataclass(frozen=True)
class FocusOverview:
    """Aggregated focus session volume, averages, and task linkage stats."""

    completed_sessions: int
    stopped_sessions: int
    total_minutes: int
    average_minutes: float
    longest_minutes: int
    linked_minutes: int
    unlinked_minutes: int
    active_days: int

    def to_dict(self) -> dict[str, Any]:
        """Serialize focus overview to a JSON-compatible dictionary."""
        return asdict(self)


@dataclass(frozen=True)
class FocusDistributionBucket:
    """Completed focus session volume and percentage share within a duration tier."""

    bucket: str
    label: str
    sessions: int
    minutes: int
    session_pct: float
    minute_pct: float

    def to_dict(self) -> dict[str, Any]:
        """Serialize focus distribution bucket to a JSON-compatible dictionary."""
        return asdict(self)


@dataclass(frozen=True)
class ActivityDay:
    """Daily productivity event count and quantized heatmap level (0-4)."""

    date: str
    tasks_completed: int
    focus_sessions: int
    focus_minutes: int
    notes_created: int
    snippets_created: int
    habit_checkins: int
    total_events: int
    level: int

    def to_dict(self) -> dict[str, Any]:
        """Serialize activity day to a JSON-compatible dictionary."""
        return asdict(self)


@dataclass(frozen=True)
class WeekdayStats:
    """Aggregated productivity counts grouped by day of week (Monday..Sunday)."""

    weekday_index: int
    weekday: str
    tasks_completed: int
    focus_sessions: int
    focus_minutes: int
    notes_created: int
    snippets_created: int
    habit_checkins: int
    total_events: int

    def to_dict(self) -> dict[str, Any]:
        """Serialize weekday stats to a JSON-compatible dictionary."""
        return asdict(self)


@dataclass(frozen=True)
class StandupReport:
    """Daily developer standup digest summarizing recent work and today's priorities."""

    date: str
    previous_date: str
    completed_yesterday: tuple[dict[str, Any], ...]
    completed_today: tuple[dict[str, Any], ...]
    focus_sessions_today: int
    focus_minutes_today: int
    overdue_tasks: tuple[dict[str, Any], ...]
    planned_tasks: tuple[dict[str, Any], ...]
    pending_habits: tuple[str, ...]
    active_day_streak: int

    def to_dict(self) -> dict[str, Any]:
        """Serialize standup report to a JSON-compatible dictionary."""
        return asdict(self)


@dataclass(frozen=True)
class PeriodMetricDelta:
    """Current vs previous period value and delta for a productivity metric."""

    metric: str
    label: str
    current: int
    previous: int
    delta: int
    change_pct: float | None

    def to_dict(self) -> dict[str, Any]:
        """Serialize metric delta to a JSON-compatible dictionary."""
        return asdict(self)


@dataclass(frozen=True)
class PeriodComparison:
    """Period-over-period comparison between two consecutive N-day windows."""

    window_days: int
    current_start: str
    current_end: str
    previous_start: str
    previous_end: str
    metrics: tuple[PeriodMetricDelta, ...]

    def to_dict(self) -> dict[str, Any]:
        """Serialize period comparison to a JSON-compatible dictionary."""
        payload = asdict(self)
        payload["metrics"] = [item.to_dict() for item in self.metrics]
        return payload


@dataclass(frozen=True)
class BacklogHealth:
    """Task backlog health, due-date distribution, staleness, and lead-time metrics."""

    as_of: str
    stale_days: int
    total_tasks: int
    open_tasks: int
    done_tasks: int
    completion_rate: float
    overdue_tasks: int
    due_today_tasks: int
    due_soon_tasks: int
    no_due_tasks: int
    stale_open_tasks: int
    avg_completion_days: float | None
    oldest_open_days: int | None
    oldest_open_task_id: int | None
    oldest_open_task_title: str | None

    def to_dict(self) -> dict[str, Any]:
        """Serialize backlog health metrics to a JSON-compatible dictionary."""
        return asdict(self)


@dataclass(frozen=True)
class VelocityWeek:
    """Productivity throughput and lead-time metrics for a 7-day window."""

    week_start: str
    week_end: str
    tasks_created: int
    tasks_completed: int
    focus_sessions: int
    focus_minutes: int
    notes_created: int
    snippets_created: int
    habit_checkins: int
    avg_lead_days: float | None

    def to_dict(self) -> dict[str, Any]:
        """Serialize weekly velocity metrics to a JSON-compatible dictionary."""
        return asdict(self)


@dataclass(frozen=True)
class VelocityReport:
    """Multi-week productivity velocity summary with per-week breakdown."""

    window_weeks: int
    start_date: str
    end_date: str
    total_tasks_completed: int
    total_focus_minutes: int
    avg_tasks_per_week: float
    avg_focus_minutes_per_week: float
    weeks: tuple[VelocityWeek, ...]

    def to_dict(self) -> dict[str, Any]:
        """Serialize velocity report to a JSON-compatible dictionary."""
        payload = asdict(self)
        payload["weeks"] = [week.to_dict() for week in self.weeks]
        return payload


@dataclass(frozen=True)
class VaultLanguageShare:
    """Snippet count and percentage share for a single programming language."""

    language: str
    snippets: int
    share_pct: float

    def to_dict(self) -> dict[str, Any]:
        """Serialize language share to a JSON-compatible dictionary."""
        return asdict(self)


@dataclass(frozen=True)
class VaultStats:
    """Knowledge vault summary covering notes, snippets, tags, and languages."""

    window_days: int
    start_date: str
    end_date: str
    total_notes: int
    total_snippets: int
    total_items: int
    notes_in_window: int
    snippets_in_window: int
    untagged_notes: int
    untagged_snippets: int
    distinct_languages: int
    distinct_tags: int
    languages: tuple[VaultLanguageShare, ...]

    def to_dict(self) -> dict[str, Any]:
        """Serialize vault stats to a JSON-compatible dictionary."""
        payload = asdict(self)
        payload["languages"] = [item.to_dict() for item in self.languages]
        return payload


def _series_to_dict(stats: WeeklyStats | TrendStats) -> dict[str, Any]:
    payload = asdict(stats)
    payload["days"] = [day.to_dict() for day in stats.days]
    return payload


def _resolve_date(raw_date: str | None) -> date:
    return Storage.resolve_date(raw_date, field_name="date")


def _validate_window_int(value: int, message: str, *, max_value: int) -> int:
    return Storage._validate_int_bounds(value, message, min_value=1, max_value=max_value)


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


def _collect_window(
    storage: Storage, num_days: int, end_date: str | None = None
) -> tuple[date, date, tuple[DailyStats, ...]]:
    end = _resolve_date(end_date)
    start = end - timedelta(days=num_days - 1)
    ordered_days = [(start + timedelta(days=offset)).isoformat() for offset in range(num_days)]
    buckets = _collect_daily_buckets(storage, set(ordered_days))
    daily_items = tuple(DailyStats(date=day_str, **buckets[day_str]) for day_str in ordered_days)
    return start, end, daily_items


def _sum_daily_metrics(daily_items: tuple[DailyStats, ...]) -> dict[str, int]:
    return {
        "tasks_created": sum(d.tasks_created for d in daily_items),
        "tasks_completed": sum(d.tasks_completed for d in daily_items),
        "focus_sessions": sum(d.focus_sessions for d in daily_items),
        "focus_minutes": sum(d.focus_minutes for d in daily_items),
        "notes_created": sum(d.notes_created for d in daily_items),
        "snippets_created": sum(d.snippets_created for d in daily_items),
        "habit_checkins": sum(d.habit_checkins for d in daily_items),
    }


def compute_weekly_stats(
    storage: Storage, end_date: str | None = None
) -> WeeklyStats:
    """Compute productivity stats across a 7-day window ending on end_date."""
    start, end, daily_items = _collect_window(storage, 7, end_date=end_date)

    return WeeklyStats(
        start_date=start.isoformat(),
        end_date=end.isoformat(),
        active_habits=len(storage.list_habits()),
        days=daily_items,
        **_sum_daily_metrics(daily_items),
    )


def compute_trend_stats(
    storage: Storage, days: int = 14, end_date: str | None = None
) -> TrendStats:
    """Compute daily productivity trend series over 1..90 days ending on end_date."""
    _validate_window_int(days, "Trend window days must be between 1 and 90.", max_value=90)
    start, end, daily_items = _collect_window(storage, days, end_date=end_date)
    return TrendStats(
        window_days=days,
        start_date=start.isoformat(),
        end_date=end.isoformat(),
        days=daily_items,
        **_sum_daily_metrics(daily_items),
    )


def _resolve_focus_window_bounds(
    days: int | None = None,
    end_date: str | None = None,
) -> tuple[str | None, str | None]:
    if days is None:
        return None, None
    _validate_window_int(days, "Focus window days must be between 1 and 365.", max_value=365)
    end = _resolve_date(end_date)
    start = end - timedelta(days=days - 1)
    return start.isoformat(), end.isoformat()


def _completed_sessions_in_window(
    storage: Storage,
    days: int | None = None,
    end_date: str | None = None,
) -> list[Any]:
    start_str, end_str = _resolve_focus_window_bounds(days=days, end_date=end_date)
    sessions = []
    for session in storage.list_sessions(limit=100_000, status="completed"):
        if start_str is not None and end_str is not None:
            session_day = _date_part(session.ended_at or session.started_at)
            if session_day is None or session_day < start_str or session_day > end_str:
                continue
        sessions.append(session)
    return sessions


def compute_focus_overview(
    storage: Storage,
    days: int | None = None,
    end_date: str | None = None,
) -> FocusOverview:
    """Compute focus session totals, averages, and task-linkage metrics."""
    start_str, end_str = _resolve_focus_window_bounds(days=days, end_date=end_date)
    completed = 0
    stopped = 0
    total_minutes = 0
    longest_minutes = 0
    linked_minutes = 0
    unlinked_minutes = 0
    active_days: set[str] = set()

    for session in storage.list_sessions(limit=100_000):
        if session.status == "running":
            continue
        session_day = _date_part(session.ended_at or session.started_at)
        if start_str is not None and end_str is not None:
            if session_day is None or session_day < start_str or session_day > end_str:
                continue
        if session.status == "stopped":
            stopped += 1
            continue
        if session.status == "completed":
            completed += 1
            total_minutes += session.duration_minutes
            if session.duration_minutes > longest_minutes:
                longest_minutes = session.duration_minutes
            if session.task_id is not None:
                linked_minutes += session.duration_minutes
            else:
                unlinked_minutes += session.duration_minutes
            if session_day is not None:
                active_days.add(session_day)

    avg = round(total_minutes / completed, 1) if completed else 0.0
    return FocusOverview(
        completed_sessions=completed,
        stopped_sessions=stopped,
        total_minutes=total_minutes,
        average_minutes=avg,
        longest_minutes=longest_minutes,
        linked_minutes=linked_minutes,
        unlinked_minutes=unlinked_minutes,
        active_days=len(active_days),
    )


_FOCUS_DISTRIBUTION_TIERS: tuple[tuple[str, str, int, int | None], ...] = (
    ("quick", "<15m", 0, 14),
    ("standard", "15-29m", 15, 29),
    ("focus", "30-59m", 30, 59),
    ("deep", "60m+", 60, None),
)


def compute_focus_distribution(
    storage: Storage,
    days: int | None = None,
    end_date: str | None = None,
) -> list[FocusDistributionBucket]:
    """Group completed focus sessions into duration tiers with session and minute shares."""
    sessions = _completed_sessions_in_window(storage, days=days, end_date=end_date)
    counts = {key: [0, 0] for key, _, _, _ in _FOCUS_DISTRIBUTION_TIERS}
    for session in sessions:
        mins = session.duration_minutes
        for key, _, low, high in _FOCUS_DISTRIBUTION_TIERS:
            if mins >= low and (high is None or mins <= high):
                counts[key][0] += 1
                counts[key][1] += mins
                break

    total_sessions = len(sessions)
    total_minutes = sum(s.duration_minutes for s in sessions)
    return [
        FocusDistributionBucket(
            bucket=key,
            label=label,
            sessions=counts[key][0],
            minutes=counts[key][1],
            session_pct=round((counts[key][0] / total_sessions) * 100, 1)
            if total_sessions
            else 0.0,
            minute_pct=round((counts[key][1] / total_minutes) * 100, 1)
            if total_minutes
            else 0.0,
        )
        for key, label, _, _ in _FOCUS_DISTRIBUTION_TIERS
    ]


def compute_focus_by_task(
    storage: Storage,
    days: int | None = None,
    end_date: str | None = None,
) -> list[TaskFocusSummary]:
    """Aggregate completed focus sessions and minutes grouped by linked task."""
    sessions = _completed_sessions_in_window(storage, days=days, end_date=end_date)
    tasks_by_id = {task.id: task.title for task in storage.list_tasks()}
    grouped: dict[int | None, list[int]] = {}
    for session in sessions:
        bucket = grouped.setdefault(session.task_id, [0, 0])
        bucket[0] += 1
        bucket[1] += session.duration_minutes

    summaries = [
        TaskFocusSummary(
            task_id=task_id,
            title=(
                tasks_by_id.get(task_id, f"Task #{task_id}")
                if task_id is not None
                else "Unlinked focus"
            ),
            sessions=counts[0],
            minutes=counts[1],
        )
        for task_id, counts in grouped.items()
    ]
    summaries.sort(key=lambda item: (-item.minutes, -item.sessions, item.title.lower()))
    return summaries


def compute_focus_by_tag(
    storage: Storage,
    days: int | None = None,
    end_date: str | None = None,
) -> list[TagFocusSummary]:
    """Aggregate completed focus sessions and minutes grouped by linked task tag."""
    sessions = _completed_sessions_in_window(storage, days=days, end_date=end_date)
    tasks_by_id = {task.id: task for task in storage.list_tasks()}
    grouped: dict[str, list[int]] = {}
    for session in sessions:
        if session.task_id is None or session.task_id not in tasks_by_id:
            keys: tuple[str, ...] = ("unlinked",)
        else:
            task = tasks_by_id[session.task_id]
            keys = task.tags if task.tags else ("untagged",)
        for key in keys:
            bucket = grouped.setdefault(key, [0, 0])
            bucket[0] += 1
            bucket[1] += session.duration_minutes

    summaries = [
        TagFocusSummary(tag=tag, sessions=counts[0], minutes=counts[1])
        for tag, counts in grouped.items()
    ]
    summaries.sort(key=lambda item: (-item.minutes, -item.sessions, item.tag))
    return summaries


def compute_priority_breakdown(
    storage: Storage, as_of: str | None = None
) -> list[PriorityBreakdown]:
    """Compute open, done, and overdue task counts grouped by priority."""
    ref_day = _resolve_date(as_of).isoformat()
    counts: dict[str, list[int]] = {
        "high": [0, 0, 0, 0],
        "medium": [0, 0, 0, 0],
        "low": [0, 0, 0, 0],
    }
    for task in storage.list_tasks():
        bucket = counts.setdefault(task.priority, [0, 0, 0, 0])
        bucket[0] += 1
        if task.status == "done":
            bucket[2] += 1
        else:
            bucket[1] += 1
            if task.due_date is not None and task.due_date < ref_day:
                bucket[3] += 1
    return [
        PriorityBreakdown(
            priority=prio,
            total=vals[0],
            open=vals[1],
            done=vals[2],
            overdue=vals[3],
        )
        for prio, vals in counts.items()
    ]


def compute_active_day_streak(
    storage: Storage, as_of: str | None = None
) -> int:
    """Compute consecutive active days across tasks, focus, notes, snippets, and habits."""
    ref_date = _resolve_date(as_of)
    ref_str = ref_date.isoformat()
    active_days: set[date] = set()

    def _record(day_str: str | None) -> None:
        if day_str and day_str <= ref_str:
            active_days.add(date.fromisoformat(day_str))

    for task in storage.list_tasks():
        _record(_date_part(task.completed_at))
    for session in storage.list_sessions(limit=100_000, status="completed"):
        _record(_date_part(session.ended_at or session.started_at))
    for note in storage.list_notes():
        _record(_date_part(note.created_at))
    for snippet in storage.list_snippets():
        _record(_date_part(snippet.created_at))
    for log in storage.list_habit_logs():
        _record(log.logged_date)

    cursor: date | None = None
    if ref_date in active_days:
        cursor = ref_date
    elif (ref_date - timedelta(days=1)) in active_days:
        cursor = ref_date - timedelta(days=1)

    streak = 0
    while cursor is not None and cursor in active_days:
        streak += 1
        cursor -= timedelta(days=1)
    return streak


def compute_habit_progress(
    storage: Storage, as_of: str | None = None
) -> list[HabitProgress]:
    """Compute weekly goal adherence and streak progress for all habits."""
    resolved_day = _resolve_date(as_of).isoformat()
    streaks = storage.list_habit_streaks(as_of=resolved_day)
    results: list[HabitProgress] = []
    for item in streaks:
        target = item.habit.target_per_week
        weekly = item.weekly_checkins
        remaining = max(0, target - weekly)
        pct = round(min(100.0, (weekly / target) * 100), 1)
        results.append(
            HabitProgress(
                habit_id=item.habit.id,
                name=item.habit.name,
                target_per_week=target,
                weekly_checkins=weekly,
                remaining=remaining,
                completion_pct=pct,
                on_track=weekly >= target,
                current_streak=item.current_streak,
                longest_streak=item.longest_streak,
                checked_today=item.checked_today,
            )
        )
    return results


def compute_tag_breakdown(
    storage: Storage,
    days: int | None = None,
    end_date: str | None = None,
) -> list[TagActivitySummary]:
    """Aggregate open/done tasks, notes, snippets, and focus minutes per tag."""
    sessions = _completed_sessions_in_window(storage, days=days, end_date=end_date)
    tasks = storage.list_tasks()
    tasks_by_id = {task.id: task for task in tasks}

    # [tasks_open, tasks_done, notes, snippets, focus_minutes]
    buckets: dict[str, list[int]] = {}

    def _bucket(tag_name: str) -> list[int]:
        return buckets.setdefault(tag_name, [0, 0, 0, 0, 0])

    for task in tasks:
        slot = 1 if task.status == "done" else 0
        for tag in task.tags:
            _bucket(tag)[slot] += 1

    for note in storage.list_notes():
        for tag in note.tags:
            _bucket(tag)[2] += 1

    for snippet in storage.list_snippets():
        for tag in snippet.tags:
            _bucket(tag)[3] += 1

    for session in sessions:
        if session.task_id is None or session.task_id not in tasks_by_id:
            continue
        for tag in tasks_by_id[session.task_id].tags:
            _bucket(tag)[4] += session.duration_minutes

    summaries = [
        TagActivitySummary(
            tag=tag,
            tasks_open=vals[0],
            tasks_done=vals[1],
            notes=vals[2],
            snippets=vals[3],
            focus_minutes=vals[4],
            total_items=vals[0] + vals[1] + vals[2] + vals[3],
        )
        for tag, vals in buckets.items()
    ]
    summaries.sort(key=lambda item: (-item.focus_minutes, -item.total_items, item.tag))
    return summaries


def build_dashboard_summary(
    storage: Storage, target_date: str | None = None
) -> dict[str, Any]:
    """Build an aggregated JSON-ready overview for the DevPulse dashboard."""
    resolved_day = _resolve_date(target_date).isoformat()
    daily = compute_daily_stats(storage, target_date=resolved_day)
    weekly = compute_weekly_stats(storage, end_date=resolved_day)
    tasks = storage.list_tasks()
    open_tasks = sum(1 for task in tasks if task.status == "todo")
    done_tasks = sum(1 for task in tasks if task.status == "done")
    overdue_tasks = len(storage.list_tasks(overdue=True, as_of=resolved_day))
    due_soon_tasks = len(storage.list_tasks(due_within=7, as_of=resolved_day))
    completion_rate = round((done_tasks / len(tasks)) * 100, 1) if tasks else 0.0
    active_session = storage.get_active_session()
    streaks = storage.list_habit_streaks(as_of=resolved_day)
    habits_on_track = sum(
        1 for item in streaks if item.weekly_checkins >= item.habit.target_per_week
    )

    return {
        "date": resolved_day,
        "daily": daily.to_dict(),
        "weekly": weekly.to_dict(),
        "counts": {
            "tasks_total": len(tasks),
            "tasks_open": open_tasks,
            "tasks_done": done_tasks,
            "tasks_overdue": overdue_tasks,
            "tasks_due_soon": due_soon_tasks,
            "task_completion_rate": completion_rate,
            "notes": len(storage.list_notes()),
            "snippets": len(storage.list_snippets()),
            "habits": len(streaks),
            "habits_on_track": habits_on_track,
        },
        "active_session": asdict(active_session) if active_session is not None else None,
        "top_streak": max((s.current_streak for s in streaks), default=0),
        "active_day_streak": compute_active_day_streak(storage, as_of=resolved_day),
    }


def compute_activity_heatmap(
    storage: Storage,
    days: int = 30,
    end_date: str | None = None,
) -> list[ActivityDay]:
    """Compute per-day activity counts and 0-4 intensity levels over 1..365 days."""
    _validate_window_int(days, "Activity window days must be between 1 and 365.", max_value=365)
    _, _, daily_items = _collect_window(storage, days, end_date=end_date)
    totals = [
        d.tasks_completed
        + d.focus_sessions
        + d.notes_created
        + d.snippets_created
        + d.habit_checkins
        for d in daily_items
    ]
    peak = max(totals, default=0)
    heatmap: list[ActivityDay] = []
    for day, total in zip(daily_items, totals):
        if total == 0 or peak == 0:
            level = 0
        else:
            level = min(4, max(1, (total * 4 + peak - 1) // peak))
        heatmap.append(
            ActivityDay(
                date=day.date,
                tasks_completed=day.tasks_completed,
                focus_sessions=day.focus_sessions,
                focus_minutes=day.focus_minutes,
                notes_created=day.notes_created,
                snippets_created=day.snippets_created,
                habit_checkins=day.habit_checkins,
                total_events=total,
                level=level,
            )
        )
    return heatmap


_WEEKDAY_NAMES = (
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
)


def compute_weekday_breakdown(
    storage: Storage,
    days: int = 30,
    end_date: str | None = None,
) -> list[WeekdayStats]:
    """Aggregate completed tasks, focus, vault activity, and habits by weekday."""
    _validate_window_int(days, "Weekday window days must be between 1 and 365.", max_value=365)
    _, _, daily_items = _collect_window(storage, days, end_date=end_date)
    buckets = [[0, 0, 0, 0, 0, 0] for _ in range(7)]
    for day in daily_items:
        idx = date.fromisoformat(day.date).weekday()
        bucket = buckets[idx]
        bucket[0] += day.tasks_completed
        bucket[1] += day.focus_sessions
        bucket[2] += day.focus_minutes
        bucket[3] += day.notes_created
        bucket[4] += day.snippets_created
        bucket[5] += day.habit_checkins

    results: list[WeekdayStats] = []
    for idx, name in enumerate(_WEEKDAY_NAMES):
        tasks_done, sessions, minutes, notes, snippets, habits = buckets[idx]
        total_events = tasks_done + sessions + notes + snippets + habits
        results.append(
            WeekdayStats(
                weekday_index=idx,
                weekday=name,
                tasks_completed=tasks_done,
                focus_sessions=sessions,
                focus_minutes=minutes,
                notes_created=notes,
                snippets_created=snippets,
                habit_checkins=habits,
                total_events=total_events,
            )
        )
    return results


def _task_standup_item(task: Any) -> dict[str, Any]:
    return {
        "id": task.id,
        "title": task.title,
        "priority": task.priority,
        "due_date": task.due_date,
    }


def build_standup_report(
    storage: Storage, target_date: str | None = None
) -> StandupReport:
    """Build a daily standup digest for target_date (default: today UTC)."""
    ref_date = _resolve_date(target_date)
    day_str = ref_date.isoformat()
    prev_str = (ref_date - timedelta(days=1)).isoformat()

    daily = compute_daily_stats(storage, target_date=day_str)
    all_tasks = storage.list_tasks(sort_by="priority")
    completed_yesterday = tuple(
        _task_standup_item(t)
        for t in all_tasks
        if t.status == "done" and _date_part(t.completed_at) == prev_str
    )
    completed_today = tuple(
        _task_standup_item(t)
        for t in all_tasks
        if t.status == "done" and _date_part(t.completed_at) == day_str
    )
    overdue = tuple(
        _task_standup_item(t)
        for t in storage.list_tasks(overdue=True, as_of=day_str, sort_by="priority")
    )
    overdue_ids = {item["id"] for item in overdue}
    planned = tuple(
        _task_standup_item(t)
        for t in all_tasks
        if t.status != "done" and t.id not in overdue_ids
    )
    streaks = storage.list_habit_streaks(as_of=day_str)
    pending_habits = tuple(s.habit.name for s in streaks if not s.checked_today)

    return StandupReport(
        date=day_str,
        previous_date=prev_str,
        completed_yesterday=completed_yesterday,
        completed_today=completed_today,
        focus_sessions_today=daily.focus_sessions,
        focus_minutes_today=daily.focus_minutes,
        overdue_tasks=overdue,
        planned_tasks=planned,
        pending_habits=pending_habits,
        active_day_streak=compute_active_day_streak(storage, as_of=day_str),
    )


_COMPARISON_METRICS: tuple[tuple[str, str], ...] = (
    ("tasks_completed", "Tasks completed"),
    ("focus_minutes", "Focus minutes"),
    ("focus_sessions", "Focus sessions"),
    ("habit_checkins", "Habit check-ins"),
    ("tasks_created", "Tasks created"),
    ("notes_created", "Notes created"),
    ("snippets_created", "Snippets created"),
)


def compute_period_comparison(
    storage: Storage,
    days: int = 7,
    end_date: str | None = None,
) -> PeriodComparison:
    """Compare productivity metrics across the last N days vs the prior N days."""
    _validate_window_int(days, "Comparison window days must be between 1 and 90.", max_value=90)

    cur_start, cur_end, cur_days = _collect_window(storage, days, end_date=end_date)
    prev_end_date = (cur_start - timedelta(days=1)).isoformat()
    prev_start, prev_end, prev_days = _collect_window(
        storage, days, end_date=prev_end_date
    )

    cur_totals = _sum_daily_metrics(cur_days)
    prev_totals = _sum_daily_metrics(prev_days)
    metrics = tuple(
        PeriodMetricDelta(
            metric=key,
            label=label,
            current=cur_totals[key],
            previous=prev_totals[key],
            delta=cur_totals[key] - prev_totals[key],
            change_pct=(
                round(((cur_totals[key] - prev_totals[key]) / prev_totals[key]) * 100, 1)
                if prev_totals[key] > 0
                else None
            ),
        )
        for key, label in _COMPARISON_METRICS
    )
    return PeriodComparison(
        window_days=days,
        current_start=cur_start.isoformat(),
        current_end=cur_end.isoformat(),
        previous_start=prev_start.isoformat(),
        previous_end=prev_end.isoformat(),
        metrics=metrics,
    )


def _task_lead_days(task: Any) -> int | None:
    created_day = _date_part(task.created_at)
    completed_day = _date_part(task.completed_at)
    if not created_day or not completed_day:
        return None
    return max(0, (date.fromisoformat(completed_day) - date.fromisoformat(created_day)).days)


def compute_backlog_health(
    storage: Storage,
    stale_days: int = 14,
    as_of: str | None = None,
) -> BacklogHealth:
    """Compute backlog health, due-date pressure, stale tasks, and average lead time."""
    if isinstance(stale_days, bool) or not isinstance(stale_days, int) or stale_days < 1 or stale_days > 365:
        raise ValueError("Stale threshold days must be between 1 and 365.")

    ref_date = _resolve_date(as_of)
    ref_day = ref_date.isoformat()
    soon_end = (ref_date + timedelta(days=7)).isoformat()
    tasks = storage.list_tasks(sort_by="oldest")

    open_tasks = 0
    done_tasks = 0
    overdue_tasks = 0
    due_today_tasks = 0
    due_soon_tasks = 0
    no_due_tasks = 0
    stale_open_tasks = 0
    lead_days: list[int] = []
    oldest_open_days: int | None = None
    oldest_open_task_id: int | None = None
    oldest_open_task_title: str | None = None

    for task in tasks:
        created_day = _date_part(task.created_at)
        if task.status == "done":
            done_tasks += 1
            lead = _task_lead_days(task)
            if lead is not None:
                lead_days.append(lead)
            continue

        open_tasks += 1
        if task.due_date is None:
            no_due_tasks += 1
        elif task.due_date < ref_day:
            overdue_tasks += 1
        else:
            if task.due_date == ref_day:
                due_today_tasks += 1
            if task.due_date <= soon_end:
                due_soon_tasks += 1

        if created_day:
            age_days = max(0, (ref_date - date.fromisoformat(created_day)).days)
            if age_days >= stale_days:
                stale_open_tasks += 1
            if oldest_open_days is None or age_days > oldest_open_days:
                oldest_open_days = age_days
                oldest_open_task_id = task.id
                oldest_open_task_title = task.title

    total_tasks = len(tasks)
    completion_rate = round((done_tasks / total_tasks) * 100, 1) if total_tasks else 0.0
    avg_completion = (
        round(sum(lead_days) / len(lead_days), 1) if lead_days else None
    )

    return BacklogHealth(
        as_of=ref_day,
        stale_days=stale_days,
        total_tasks=total_tasks,
        open_tasks=open_tasks,
        done_tasks=done_tasks,
        completion_rate=completion_rate,
        overdue_tasks=overdue_tasks,
        due_today_tasks=due_today_tasks,
        due_soon_tasks=due_soon_tasks,
        no_due_tasks=no_due_tasks,
        stale_open_tasks=stale_open_tasks,
        avg_completion_days=avg_completion,
        oldest_open_days=oldest_open_days,
        oldest_open_task_id=oldest_open_task_id,
        oldest_open_task_title=oldest_open_task_title,
    )


def compute_velocity_stats(
    storage: Storage,
    weeks: int = 6,
    end_date: str | None = None,
) -> VelocityReport:
    """Compute weekly throughput and lead-time velocity across N consecutive 7-day weeks."""
    if isinstance(weeks, bool) or not isinstance(weeks, int) or weeks < 1 or weeks > 26:
        raise ValueError("Velocity window weeks must be between 1 and 26.")

    start, end, daily_items = _collect_window(storage, weeks * 7, end_date=end_date)
    lead_by_day: dict[str, list[int]] = {}
    for task in storage.list_tasks(status="done"):
        completed_day = _date_part(task.completed_at)
        lead = _task_lead_days(task)
        if completed_day and lead is not None:
            lead_by_day.setdefault(completed_day, []).append(lead)

    week_items: list[VelocityWeek] = []
    for idx in range(weeks):
        chunk = daily_items[idx * 7 : (idx + 1) * 7]
        week_leads = [
            lead
            for day in chunk
            for lead in lead_by_day.get(day.date, ())
        ]
        avg_lead = round(sum(week_leads) / len(week_leads), 1) if week_leads else None
        week_items.append(
            VelocityWeek(
                week_start=chunk[0].date,
                week_end=chunk[-1].date,
                avg_lead_days=avg_lead,
                **_sum_daily_metrics(chunk),
            )
        )

    total_tasks_completed = sum(item.tasks_completed for item in week_items)
    total_focus_minutes = sum(item.focus_minutes for item in week_items)
    return VelocityReport(
        window_weeks=weeks,
        start_date=start.isoformat(),
        end_date=end.isoformat(),
        total_tasks_completed=total_tasks_completed,
        total_focus_minutes=total_focus_minutes,
        avg_tasks_per_week=round(total_tasks_completed / weeks, 1),
        avg_focus_minutes_per_week=round(total_focus_minutes / weeks, 1),
        weeks=tuple(week_items),
    )


def compute_vault_stats(
    storage: Storage,
    days: int = 30,
    end_date: str | None = None,
) -> VaultStats:
    """Compute knowledge vault totals, recent additions, untagged counts, and language shares."""
    _validate_window_int(days, "Vault window days must be between 1 and 365.", max_value=365)
    end = _resolve_date(end_date)
    start = end - timedelta(days=days - 1)
    start_str = start.isoformat()
    end_str = end.isoformat()

    notes = storage.list_notes()
    snippets = storage.list_snippets()
    vault_tags: set[str] = set()

    notes_in_window = 0
    untagged_notes = 0
    for note in notes:
        if not note.tags:
            untagged_notes += 1
        vault_tags.update(note.tags)
        note_day = _date_part(note.created_at)
        if note_day is not None and start_str <= note_day <= end_str:
            notes_in_window += 1

    snippets_in_window = 0
    untagged_snippets = 0
    lang_counts: dict[str, int] = {}
    for snippet in snippets:
        if not snippet.tags:
            untagged_snippets += 1
        vault_tags.update(snippet.tags)
        lang_counts[snippet.language] = lang_counts.get(snippet.language, 0) + 1
        snip_day = _date_part(snippet.created_at)
        if snip_day is not None and start_str <= snip_day <= end_str:
            snippets_in_window += 1

    total_notes = len(notes)
    total_snippets = len(snippets)
    languages = tuple(
        VaultLanguageShare(
            language=lang,
            snippets=count,
            share_pct=round((count / total_snippets) * 100, 1) if total_snippets else 0.0,
        )
        for lang, count in sorted(lang_counts.items(), key=lambda item: (-item[1], item[0]))
    )
    return VaultStats(
        window_days=days,
        start_date=start_str,
        end_date=end_str,
        total_notes=total_notes,
        total_snippets=total_snippets,
        total_items=total_notes + total_snippets,
        notes_in_window=notes_in_window,
        snippets_in_window=snippets_in_window,
        untagged_notes=untagged_notes,
        untagged_snippets=untagged_snippets,
        distinct_languages=len(languages),
        distinct_tags=len(vault_tags),
        languages=languages,
    )
