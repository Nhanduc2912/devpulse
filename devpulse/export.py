"""Export and backup utilities (JSON, CSV, Markdown) for DevPulse."""

from __future__ import annotations

import csv
import io
import json
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Sequence

from devpulse.analytics import (
    ActivityDay,
    BacklogHealth,
    DailyStats,
    FocusDistributionBucket,
    FocusOverview,
    HabitProgress,
    PeriodComparison,
    PriorityBreakdown,
    StandupReport,
    TagActivitySummary,
    TagFocusSummary,
    TaskFocusSummary,
    TrendStats,
    VaultStats,
    VelocityReport,
    WeekdayStats,
    WeeklyStats,
)
from devpulse.storage import Storage

SUPPORTED_FORMATS = ("json", "csv", "md")
SUPPORTED_ENTITIES = ("all", "tasks", "sessions", "notes", "snippets", "habits")


def build_snapshot_payload(storage: Storage, entity: str = "all") -> dict[str, Any]:
    """Collect a serializable dictionary of stored DevPulse records."""
    if entity not in SUPPORTED_ENTITIES:
        raise ValueError(f"Unsupported export entity: {entity}")

    payload: dict[str, Any] = {
        "exported_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    if entity in {"all", "tasks"}:
        payload["tasks"] = [asdict(t) for t in storage.list_tasks()]
    if entity in {"all", "sessions"}:
        payload["sessions"] = [asdict(s) for s in storage.list_sessions(limit=100_000)]
    if entity in {"all", "notes"}:
        payload["notes"] = [asdict(n) for n in storage.list_notes()]
    if entity in {"all", "snippets"}:
        payload["snippets"] = [asdict(s) for s in storage.list_snippets()]
    if entity in {"all", "habits"}:
        payload["habits"] = [asdict(h) for h in storage.list_habits()]
        payload["habit_logs"] = [asdict(l) for l in storage.list_habit_logs()]
    return payload


def _snapshot_to_csv(payload: dict[str, Any]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(
        ["entity", "id", "title", "status_or_meta", "tags", "created_at", "details"]
    )
    for task in payload.get("tasks", ()):
        writer.writerow(
            [
                "task",
                task["id"],
                task["title"],
                f"{task['status']}:{task['priority']}",
                ",".join(task["tags"]),
                task["created_at"],
                task.get("due_date") or "",
            ]
        )
    for session in payload.get("sessions", ()):
        writer.writerow(
            [
                "session",
                session["id"],
                session["label"],
                f"{session['status']}:{session['duration_minutes']}m",
                "",
                session["started_at"],
                session.get("ended_at") or "",
            ]
        )
    for note in payload.get("notes", ()):
        writer.writerow(
            [
                "note",
                note["id"],
                note["title"],
                "",
                ",".join(note["tags"]),
                note["created_at"],
                note["body"],
            ]
        )
    for snippet in payload.get("snippets", ()):
        writer.writerow(
            [
                "snippet",
                snippet["id"],
                snippet["title"],
                snippet["language"],
                ",".join(snippet["tags"]),
                snippet["created_at"],
                snippet["code"],
            ]
        )
    for habit in payload.get("habits", ()):
        writer.writerow(
            [
                "habit",
                habit["id"],
                habit["name"],
                f"target:{habit['target_per_week']}/week",
                "",
                habit["created_at"],
                "",
            ]
        )
    return buf.getvalue()


def _snapshot_to_markdown(payload: dict[str, Any]) -> str:
    lines = ["# DevPulse Export", f"_Exported at: {payload['exported_at']}_", ""]

    if "tasks" in payload:
        lines.append("## Tasks")
        tasks = payload["tasks"]
        if not tasks:
            lines.append("- _None_")
        for task in tasks:
            mark = "x" if task["status"] == "done" else " "
            tags = f" [{', '.join(task['tags'])}]" if task["tags"] else ""
            due = f" (due {task['due_date']})" if task.get("due_date") else ""
            lines.append(
                f"- [{mark}] #{task['id']} ({task['priority']}) {task['title']}{tags}{due}"
            )
        lines.append("")

    if "sessions" in payload:
        lines.append("## Focus Sessions")
        sessions = payload["sessions"]
        if not sessions:
            lines.append("- _None_")
        for session in sessions:
            task_note = f" [task #{session['task_id']}]" if session.get("task_id") else ""
            lines.append(
                f"- #{session['id']} [{session['status']}] {session['label']} "
                f"({session['duration_minutes']}m){task_note}"
            )
        lines.append("")

    if "notes" in payload:
        lines.append("## Notes")
        notes = payload["notes"]
        if not notes:
            lines.append("- _None_")
        for note in notes:
            tags = f" [{', '.join(note['tags'])}]" if note["tags"] else ""
            lines.append(f"### #{note['id']} {note['title']}{tags}")
            if note["body"]:
                lines.append(note["body"])
            lines.append("")

    if "snippets" in payload:
        lines.append("## Code Snippets")
        snippets = payload["snippets"]
        if not snippets:
            lines.append("- _None_")
        for snippet in snippets:
            tags = f" [{', '.join(snippet['tags'])}]" if snippet.get("tags") else ""
            lines.append(
                f"### #{snippet['id']} {snippet['title']} ({snippet['language']}){tags}"
            )
            lines.append(f"```{snippet['language']}")
            lines.append(snippet["code"])
            lines.append("```")
            lines.append("")

    if "habits" in payload:
        lines.append("## Habits")
        habits = payload["habits"]
        if not habits:
            lines.append("- _None_")
        for habit in habits:
            lines.append(
                f"- #{habit['id']} {habit['name']} (target: {habit['target_per_week']}/week)"
            )
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def _validate_format(fmt: str) -> None:
    if fmt not in SUPPORTED_FORMATS:
        raise ValueError(f"Unsupported export format: {fmt}")


def _rows_to_csv(headers: Sequence[str], rows: Iterable[Sequence[object]]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(headers)
    for row in rows:
        writer.writerow(row)
    return buf.getvalue()


def _items_to_json(items: Sequence[Any]) -> str:
    return json.dumps({"items": [item.to_dict() for item in items]}, indent=2) + "\n"


def _write_if_requested(content: str, output_path: Path | None) -> str:
    if output_path is not None:
        target = Path(output_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    return content


def export_snapshot(
    storage: Storage,
    fmt: str = "json",
    entity: str = "all",
    output_path: Path | None = None,
) -> str:
    """Export DevPulse records in json, csv, or md format."""
    _validate_format(fmt)
    payload = build_snapshot_payload(storage, entity=entity)
    if fmt == "json":
        content = json.dumps(payload, indent=2) + "\n"
    elif fmt == "csv":
        content = _snapshot_to_csv(payload)
    else:
        content = _snapshot_to_markdown(payload)
    return _write_if_requested(content, output_path)


def export_stats(
    stats: DailyStats | WeeklyStats | TrendStats,
    fmt: str = "json",
    output_path: Path | None = None,
) -> str:
    """Export daily, weekly, or trend analytics in json, csv, or md format."""
    _validate_format(fmt)
    if fmt == "json":
        content = json.dumps(stats.to_dict(), indent=2) + "\n"
    elif fmt == "csv":
        rows = stats.days if isinstance(stats, (WeeklyStats, TrendStats)) else (stats,)
        content = _rows_to_csv(
            [
                "date",
                "tasks_created",
                "tasks_completed",
                "focus_sessions",
                "focus_minutes",
                "notes_created",
                "snippets_created",
                "habit_checkins",
            ],
            [
                [
                    row.date,
                    row.tasks_created,
                    row.tasks_completed,
                    row.focus_sessions,
                    row.focus_minutes,
                    row.notes_created,
                    row.snippets_created,
                    row.habit_checkins,
                ]
                for row in rows
            ],
        )
    else:
        if isinstance(stats, WeeklyStats):
            header = f"# Weekly Stats ({stats.start_date} to {stats.end_date})"
            extra = f"- Active habits: {stats.active_habits}"
        elif isinstance(stats, TrendStats):
            header = (
                f"# Trend Stats ({stats.window_days} days: "
                f"{stats.start_date} to {stats.end_date})"
            )
            extra = None
        else:
            header = f"# Daily Stats ({stats.date})"
            extra = None
        lines = [
            header,
            "",
            f"- Tasks completed: {stats.tasks_completed} / {stats.tasks_created} created",
            f"- Focus sessions: {stats.focus_sessions} ({stats.focus_minutes}m)",
            f"- Notes created: {stats.notes_created}",
            f"- Snippets created: {stats.snippets_created}",
            f"- Habit check-ins: {stats.habit_checkins}",
        ]
        if extra is not None:
            lines.append(extra)
        content = "\n".join(lines) + "\n"

    return _write_if_requested(content, output_path)


def export_focus_summary(
    items: Sequence[TaskFocusSummary],
    fmt: str = "json",
    output_path: Path | None = None,
) -> str:
    """Export per-task focus breakdown in json, csv, or md format."""
    _validate_format(fmt)
    if fmt == "json":
        content = _items_to_json(items)
    elif fmt == "csv":
        content = _rows_to_csv(
            ["task_id", "title", "sessions", "minutes"],
            [
                [
                    item.task_id if item.task_id is not None else "",
                    item.title,
                    item.sessions,
                    item.minutes,
                ]
                for item in items
            ],
        )
    else:
        lines = ["# Focus Time by Task", ""]
        if not items:
            lines.append("- _None_")
        for item in items:
            prefix = f"#{item.task_id} " if item.task_id is not None else ""
            lines.append(
                f"- {prefix}{item.title}: {item.minutes}m ({item.sessions} sessions)"
            )
        content = "\n".join(lines) + "\n"

    return _write_if_requested(content, output_path)


def export_priority_breakdown(
    items: Sequence[PriorityBreakdown],
    fmt: str = "json",
    output_path: Path | None = None,
) -> str:
    """Export task priority breakdown in json, csv, or md format."""
    _validate_format(fmt)
    if fmt == "json":
        content = _items_to_json(items)
    elif fmt == "csv":
        content = _rows_to_csv(
            ["priority", "open", "done", "overdue", "total"],
            [
                [item.priority, item.open, item.done, item.overdue, item.total]
                for item in items
            ],
        )
    else:
        lines = ["# Task Priority Breakdown", ""]
        for item in items:
            lines.append(
                f"- {item.priority}: {item.open} open ({item.overdue} overdue), "
                f"{item.done} done (total: {item.total})"
            )
        content = "\n".join(lines) + "\n"

    return _write_if_requested(content, output_path)


def export_tag_focus(
    items: Sequence[TagFocusSummary],
    fmt: str = "json",
    output_path: Path | None = None,
) -> str:
    """Export per-tag focus breakdown in json, csv, or md format."""
    _validate_format(fmt)
    if fmt == "json":
        content = _items_to_json(items)
    elif fmt == "csv":
        content = _rows_to_csv(
            ["tag", "sessions", "minutes"],
            [[item.tag, item.sessions, item.minutes] for item in items],
        )
    else:
        lines = ["# Focus Time by Tag", ""]
        if not items:
            lines.append("- _None_")
        for item in items:
            lines.append(f"- {item.tag}: {item.minutes}m ({item.sessions} sessions)")
        content = "\n".join(lines) + "\n"

    return _write_if_requested(content, output_path)


def export_habit_progress(
    items: Sequence[HabitProgress],
    fmt: str = "json",
    output_path: Path | None = None,
) -> str:
    """Export weekly habit goal progress in json, csv, or md format."""
    _validate_format(fmt)
    if fmt == "json":
        content = _items_to_json(items)
    elif fmt == "csv":
        content = _rows_to_csv(
            [
                "habit_id",
                "name",
                "weekly_checkins",
                "target_per_week",
                "completion_pct",
                "on_track",
                "current_streak",
                "longest_streak",
            ],
            [
                [
                    item.habit_id,
                    item.name,
                    item.weekly_checkins,
                    item.target_per_week,
                    item.completion_pct,
                    "yes" if item.on_track else "no",
                    item.current_streak,
                    item.longest_streak,
                ]
                for item in items
            ],
        )
    else:
        lines = ["# Habit Progress", ""]
        if not items:
            lines.append("- _None_")
        for item in items:
            status = "on-track" if item.on_track else f"{item.remaining} left"
            lines.append(
                f"- #{item.habit_id} {item.name}: "
                f"{item.weekly_checkins}/{item.target_per_week} "
                f"({item.completion_pct}%, {status}) [streak: {item.current_streak}d]"
            )
        content = "\n".join(lines) + "\n"

    return _write_if_requested(content, output_path)


def export_tag_breakdown(
    items: Sequence[TagActivitySummary],
    fmt: str = "json",
    output_path: Path | None = None,
) -> str:
    """Export cross-entity tag activity breakdown in json, csv, or md format."""
    _validate_format(fmt)
    if fmt == "json":
        content = _items_to_json(items)
    elif fmt == "csv":
        content = _rows_to_csv(
            [
                "tag",
                "tasks_open",
                "tasks_done",
                "notes",
                "snippets",
                "focus_minutes",
                "total_items",
            ],
            [
                [
                    item.tag,
                    item.tasks_open,
                    item.tasks_done,
                    item.notes,
                    item.snippets,
                    item.focus_minutes,
                    item.total_items,
                ]
                for item in items
            ],
        )
    else:
        lines = ["# Tag Activity Breakdown", ""]
        if not items:
            lines.append("- _None_")
        for item in items:
            lines.append(
                f"- {item.tag}: {item.tasks_open} open / {item.tasks_done} done tasks, "
                f"{item.notes} notes, {item.snippets} snippets, {item.focus_minutes}m focus"
            )
        content = "\n".join(lines) + "\n"

    return _write_if_requested(content, output_path)


def export_focus_overview(
    overview: FocusOverview,
    fmt: str = "json",
    output_path: Path | None = None,
) -> str:
    """Export focus session overview metrics in json, csv, or md format."""
    _validate_format(fmt)
    if fmt == "json":
        content = json.dumps(overview.to_dict(), indent=2) + "\n"
    elif fmt == "csv":
        content = _rows_to_csv(
            [
                "completed_sessions",
                "stopped_sessions",
                "total_minutes",
                "average_minutes",
                "longest_minutes",
                "linked_minutes",
                "unlinked_minutes",
                "active_days",
            ],
            [
                [
                    overview.completed_sessions,
                    overview.stopped_sessions,
                    overview.total_minutes,
                    overview.average_minutes,
                    overview.longest_minutes,
                    overview.linked_minutes,
                    overview.unlinked_minutes,
                    overview.active_days,
                ]
            ],
        )
    else:
        lines = [
            "# Focus Session Overview",
            "",
            f"- Completed sessions: {overview.completed_sessions} (stopped: {overview.stopped_sessions})",
            f"- Total focus time: {overview.total_minutes}m across {overview.active_days} active days",
            f"- Average / longest session: {overview.average_minutes}m / {overview.longest_minutes}m",
            f"- Task-linked / unlinked focus: {overview.linked_minutes}m / {overview.unlinked_minutes}m",
        ]
        content = "\n".join(lines) + "\n"

    return _write_if_requested(content, output_path)


def export_focus_distribution(
    items: Sequence[FocusDistributionBucket],
    fmt: str = "json",
    output_path: Path | None = None,
) -> str:
    """Export focus duration distribution buckets in json, csv, or md format."""
    _validate_format(fmt)
    if fmt == "json":
        content = _items_to_json(items)
    elif fmt == "csv":
        content = _rows_to_csv(
            ["bucket", "label", "sessions", "minutes", "session_pct", "minute_pct"],
            [
                [
                    item.bucket,
                    item.label,
                    item.sessions,
                    item.minutes,
                    item.session_pct,
                    item.minute_pct,
                ]
                for item in items
            ],
        )
    else:
        lines = ["# Focus Duration Distribution", ""]
        for item in items:
            lines.append(
                f"- {item.label} ({item.bucket}): {item.sessions} sessions ({item.session_pct}%), "
                f"{item.minutes}m ({item.minute_pct}%)"
            )
        content = "\n".join(lines) + "\n"

    return _write_if_requested(content, output_path)


def export_activity_heatmap(
    items: Sequence[ActivityDay],
    fmt: str = "json",
    output_path: Path | None = None,
) -> str:
    """Export multi-day activity heatmap metrics in json, csv, or md format."""
    _validate_format(fmt)
    if fmt == "json":
        content = _items_to_json(items)
    elif fmt == "csv":
        content = _rows_to_csv(
            [
                "date",
                "tasks_completed",
                "focus_sessions",
                "focus_minutes",
                "notes_created",
                "snippets_created",
                "habit_checkins",
                "total_events",
                "level",
            ],
            [
                [
                    item.date,
                    item.tasks_completed,
                    item.focus_sessions,
                    item.focus_minutes,
                    item.notes_created,
                    item.snippets_created,
                    item.habit_checkins,
                    item.total_events,
                    item.level,
                ]
                for item in items
            ],
        )
    else:
        lines = ["# Activity Heatmap", ""]
        if not items:
            lines.append("- _None_")
        for item in items:
            lines.append(
                f"- {item.date}: {item.total_events} events (level {item.level}/4, "
                f"{item.focus_minutes}m focus, {item.tasks_completed} tasks)"
            )
        content = "\n".join(lines) + "\n"

    return _write_if_requested(content, output_path)


def export_weekday_breakdown(
    items: Sequence[WeekdayStats],
    fmt: str = "json",
    output_path: Path | None = None,
) -> str:
    """Export weekday productivity breakdown in json, csv, or md format."""
    _validate_format(fmt)
    if fmt == "json":
        content = _items_to_json(items)
    elif fmt == "csv":
        content = _rows_to_csv(
            [
                "weekday",
                "tasks_completed",
                "focus_sessions",
                "focus_minutes",
                "notes_created",
                "snippets_created",
                "habit_checkins",
                "total_events",
            ],
            [
                [
                    item.weekday,
                    item.tasks_completed,
                    item.focus_sessions,
                    item.focus_minutes,
                    item.notes_created,
                    item.snippets_created,
                    item.habit_checkins,
                    item.total_events,
                ]
                for item in items
            ],
        )
    else:
        lines = ["# Weekday Productivity Breakdown", ""]
        if not items:
            lines.append("- _None_")
        for item in items:
            lines.append(
                f"- {item.weekday}: {item.total_events} events "
                f"({item.focus_minutes}m focus, {item.tasks_completed} tasks, "
                f"{item.habit_checkins} habits)"
            )
        content = "\n".join(lines) + "\n"

    return _write_if_requested(content, output_path)


def _append_standup_task_lines(
    lines: list[str], tasks: Sequence[dict[str, Any]]
) -> None:
    if not tasks:
        lines.append("- _None_")
        return
    for item in tasks:
        due = f" (due {item['due_date']})" if item.get("due_date") else ""
        lines.append(f"- #{item['id']} [{item['priority']}] {item['title']}{due}")


def export_standup_report(
    report: StandupReport,
    fmt: str = "md",
    output_path: Path | None = None,
) -> str:
    """Export daily standup report in json, csv, or md format."""
    _validate_format(fmt)
    if fmt == "json":
        content = json.dumps(report.to_dict(), indent=2) + "\n"
    elif fmt == "csv":
        rows: list[list[object]] = []
        for section, items in (
            ("completed_yesterday", report.completed_yesterday),
            ("completed_today", report.completed_today),
            ("overdue", report.overdue_tasks),
            ("planned", report.planned_tasks),
        ):
            for item in items:
                rows.append(
                    [section, item["title"], item["priority"], item.get("due_date") or ""]
                )
        for habit_name in report.pending_habits:
            rows.append(["pending_habit", habit_name, "", ""])
        content = _rows_to_csv(["section", "item", "priority", "due_date"], rows)
    else:
        lines = [
            f"# Daily Standup ({report.date})",
            "",
            f"## Yesterday ({report.previous_date})",
        ]
        _append_standup_task_lines(lines, report.completed_yesterday)
        lines.extend(
            [
                "",
                "## Today",
                f"- Focus: {report.focus_minutes_today}m ({report.focus_sessions_today} sessions) "
                f"| Active streak: {report.active_day_streak}d",
                "",
                "### Completed Today",
            ]
        )
        _append_standup_task_lines(lines, report.completed_today)
        lines.extend(["", "### Planned"])
        _append_standup_task_lines(lines, report.planned_tasks)
        lines.extend(["", "## Overdue / Attention"])
        _append_standup_task_lines(lines, report.overdue_tasks)
        lines.extend(["", "## Pending Habits"])
        if report.pending_habits:
            lines.extend(f"- {name}" for name in report.pending_habits)
        else:
            lines.append("- _All checked in_")
        content = "\n".join(lines) + "\n"

    return _write_if_requested(content, output_path)


def export_period_comparison(
    comparison: PeriodComparison,
    fmt: str = "json",
    output_path: Path | None = None,
) -> str:
    """Export period-over-period comparison metrics in json, csv, or md format."""
    _validate_format(fmt)
    if fmt == "json":
        content = json.dumps(comparison.to_dict(), indent=2) + "\n"
    elif fmt == "csv":
        content = _rows_to_csv(
            ["metric", "label", "current", "previous", "delta", "change_pct"],
            [
                [
                    item.metric,
                    item.label,
                    item.current,
                    item.previous,
                    item.delta,
                    item.change_pct if item.change_pct is not None else "",
                ]
                for item in comparison.metrics
            ],
        )
    else:
        lines = [
            f"# Period Comparison ({comparison.window_days}d: "
            f"{comparison.current_start}..{comparison.current_end} vs "
            f"{comparison.previous_start}..{comparison.previous_end})",
            "",
        ]
        for item in comparison.metrics:
            delta_str = f"+{item.delta}" if item.delta > 0 else str(item.delta)
            pct_str = (
                f", {'+' if item.change_pct > 0 else ''}{item.change_pct}%"
                if item.change_pct is not None
                else ""
            )
            lines.append(
                f"- {item.label}: {item.current} (prev {item.previous}, {delta_str}{pct_str})"
            )
        content = "\n".join(lines) + "\n"

    return _write_if_requested(content, output_path)


def export_backlog_health(
    health: BacklogHealth,
    fmt: str = "json",
    output_path: Path | None = None,
) -> str:
    """Export task backlog health metrics in json, csv, or md format."""
    _validate_format(fmt)
    if fmt == "json":
        content = json.dumps(health.to_dict(), indent=2) + "\n"
    elif fmt == "csv":
        content = _rows_to_csv(
            [
                "as_of",
                "stale_days",
                "total_tasks",
                "open_tasks",
                "done_tasks",
                "completion_rate",
                "overdue_tasks",
                "due_today_tasks",
                "due_soon_tasks",
                "no_due_tasks",
                "stale_open_tasks",
                "avg_completion_days",
                "oldest_open_days",
                "oldest_open_task_id",
                "oldest_open_task_title",
            ],
            [
                [
                    health.as_of,
                    health.stale_days,
                    health.total_tasks,
                    health.open_tasks,
                    health.done_tasks,
                    health.completion_rate,
                    health.overdue_tasks,
                    health.due_today_tasks,
                    health.due_soon_tasks,
                    health.no_due_tasks,
                    health.stale_open_tasks,
                    health.avg_completion_days if health.avg_completion_days is not None else "",
                    health.oldest_open_days if health.oldest_open_days is not None else "",
                    health.oldest_open_task_id if health.oldest_open_task_id is not None else "",
                    health.oldest_open_task_title or "",
                ]
            ],
        )
    else:
        avg_lead = (
            f"{health.avg_completion_days}d"
            if health.avg_completion_days is not None
            else "-"
        )
        oldest_desc = (
            f"#{health.oldest_open_task_id} {health.oldest_open_task_title} ({health.oldest_open_days}d)"
            if health.oldest_open_task_id is not None
            else "-"
        )
        lines = [
            f"# Backlog Health ({health.as_of})",
            "",
            f"- Tasks: {health.open_tasks} open / {health.done_tasks} done (total {health.total_tasks}, {health.completion_rate}% complete)",
            f"- Due pressure: {health.overdue_tasks} overdue, {health.due_today_tasks} due today, {health.due_soon_tasks} due soon, {health.no_due_tasks} no due date",
            f"- Stale (>={health.stale_days}d): {health.stale_open_tasks} open",
            f"- Avg completion lead time: {avg_lead}",
            f"- Oldest open task: {oldest_desc}",
        ]
        content = "\n".join(lines) + "\n"

    return _write_if_requested(content, output_path)


def export_velocity_report(
    report: VelocityReport,
    fmt: str = "json",
    output_path: Path | None = None,
) -> str:
    """Export multi-week velocity analytics in json, csv, or md format."""
    _validate_format(fmt)
    if fmt == "json":
        content = json.dumps(report.to_dict(), indent=2) + "\n"
    elif fmt == "csv":
        content = _rows_to_csv(
            [
                "week_start",
                "week_end",
                "tasks_created",
                "tasks_completed",
                "focus_sessions",
                "focus_minutes",
                "notes_created",
                "snippets_created",
                "habit_checkins",
                "avg_lead_days",
            ],
            [
                [
                    w.week_start,
                    w.week_end,
                    w.tasks_created,
                    w.tasks_completed,
                    w.focus_sessions,
                    w.focus_minutes,
                    w.notes_created,
                    w.snippets_created,
                    w.habit_checkins,
                    w.avg_lead_days if w.avg_lead_days is not None else "",
                ]
                for w in report.weeks
            ],
        )
    else:
        lines = [
            f"# Weekly Velocity ({report.window_weeks}w: {report.start_date}..{report.end_date})",
            "",
            f"- Average: {report.avg_tasks_per_week} tasks/week, {report.avg_focus_minutes_per_week}m focus/week",
            "",
        ]
        for w in report.weeks:
            lead = f"{w.avg_lead_days}d" if w.avg_lead_days is not None else "-"
            lines.append(
                f"- {w.week_start}..{w.week_end}: {w.tasks_completed} tasks, "
                f"{w.focus_minutes}m focus ({w.focus_sessions} sessions), "
                f"{w.habit_checkins} habits, avg lead {lead}"
            )
        content = "\n".join(lines) + "\n"

    return _write_if_requested(content, output_path)


def export_vault_stats(
    stats: VaultStats,
    fmt: str = "json",
    output_path: Path | None = None,
) -> str:
    """Export knowledge vault statistics in json, csv, or md format."""
    _validate_format(fmt)
    if fmt == "json":
        content = json.dumps(stats.to_dict(), indent=2) + "\n"
    elif fmt == "csv":
        content = _rows_to_csv(
            [
                "window_days",
                "start_date",
                "end_date",
                "total_notes",
                "total_snippets",
                "total_items",
                "notes_in_window",
                "snippets_in_window",
                "untagged_notes",
                "untagged_snippets",
                "distinct_languages",
                "distinct_tags",
            ],
            [
                [
                    stats.window_days,
                    stats.start_date,
                    stats.end_date,
                    stats.total_notes,
                    stats.total_snippets,
                    stats.total_items,
                    stats.notes_in_window,
                    stats.snippets_in_window,
                    stats.untagged_notes,
                    stats.untagged_snippets,
                    stats.distinct_languages,
                    stats.distinct_tags,
                ]
            ],
        )
    else:
        lines = [
            f"# Knowledge Vault Stats ({stats.window_days}d: {stats.start_date}..{stats.end_date})",
            "",
            f"- Totals: {stats.total_items} items ({stats.total_notes} notes, {stats.total_snippets} snippets)",
            f"- Recent ({stats.window_days}d): {stats.notes_in_window} notes, {stats.snippets_in_window} snippets",
            f"- Untagged: {stats.untagged_notes} notes, {stats.untagged_snippets} snippets",
            f"- Diversity: {stats.distinct_languages} languages, {stats.distinct_tags} tags",
        ]
        if stats.languages:
            lines.append("")
            lines.append("## Snippet Languages")
            for lang in stats.languages:
                lines.append(
                    f"- {lang.language}: {lang.snippets} snippets ({lang.share_pct}%)"
                )
        content = "\n".join(lines) + "\n"

    return _write_if_requested(content, output_path)


def _load_snapshot_dict(source: dict[str, Any] | str | Path) -> dict[str, Any]:
    if isinstance(source, Path):
        if not source.is_file():
            raise ValueError(f"Backup file not found: {source}")
        raw = source.read_text(encoding="utf-8")
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON backup file: {exc}") from exc
    elif isinstance(source, str):
        try:
            parsed = json.loads(source)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON snapshot payload: {exc}") from exc
    else:
        parsed = source
    if not isinstance(parsed, dict):
        raise ValueError("Snapshot payload must be a JSON object.")
    return parsed


def _require_record_list(payload: dict[str, Any], key: str) -> list[dict[str, Any]]:
    raw = payload.get(key)
    if raw is None:
        return []
    if not isinstance(raw, list) or not all(isinstance(item, dict) for item in raw):
        raise ValueError(f"Snapshot field '{key}' must be a list of objects.")
    return raw


def import_snapshot(
    storage: Storage,
    source: dict[str, Any] | str | Path,
    *,
    entity: str = "all",
    dry_run: bool = False,
) -> dict[str, int]:
    """Import records from a JSON snapshot payload or file with ID remapping."""
    if entity not in SUPPORTED_ENTITIES:
        raise ValueError(f"Unsupported import entity: {entity}")

    payload = _load_snapshot_dict(source)
    now_iso = storage._now_iso()

    raw_tasks = _require_record_list(payload, "tasks") if entity in {"all", "tasks"} else []
    raw_sessions = (
        _require_record_list(payload, "sessions") if entity in {"all", "sessions"} else []
    )
    raw_notes = _require_record_list(payload, "notes") if entity in {"all", "notes"} else []
    raw_snippets = (
        _require_record_list(payload, "snippets") if entity in {"all", "snippets"} else []
    )
    raw_habits = _require_record_list(payload, "habits") if entity in {"all", "habits"} else []
    raw_logs = (
        _require_record_list(payload, "habit_logs") if entity in {"all", "habits"} else []
    )

    prepared_tasks: list[tuple[int | None, str, str, str, str, str | None, str, str | None]] = []
    for item in raw_tasks:
        title = Storage._validate_required_str(item.get("title", ""), "Task title")
        priority = Storage._validate_priority(str(item.get("priority", "medium")))
        status = str(item.get("status", "todo"))
        if status not in {"todo", "done"}:
            raise ValueError(f"Invalid task status: {status}")
        _, tags_str = Storage._serialize_tags(item.get("tags"))
        due_date = Storage._parse_due_date(item.get("due_date"))
        created_at = str(item.get("created_at") or now_iso)
        completed_at = item.get("completed_at")
        if status == "done" and not completed_at:
            completed_at = created_at
        elif status == "todo":
            completed_at = None
        old_id = item.get("id") if isinstance(item.get("id"), int) else None
        prepared_tasks.append(
            (old_id, title, priority, status, tags_str, due_date, created_at, completed_at)
        )

    prepared_sessions: list[tuple[str, int | None, int, str, str, str]] = []
    for item in raw_sessions:
        label = Storage._validate_required_str(item.get("label", ""), "Session label")
        duration = Storage._validate_positive_int(
            item.get("duration_minutes"),
            "Duration must be a positive number of minutes.",
        )
        status = str(item.get("status", "completed"))
        if status not in {"completed", "stopped", "running"}:
            raise ValueError(f"Invalid session status: {status}")
        norm_status = "stopped" if status == "running" else status
        started_at = str(item.get("started_at") or now_iso)
        ended_at = str(item.get("ended_at") or started_at)
        raw_tid = item.get("task_id")
        old_tid = raw_tid if isinstance(raw_tid, int) and not isinstance(raw_tid, bool) else None
        prepared_sessions.append((label, old_tid, duration, started_at, ended_at, norm_status))

    prepared_notes: list[tuple[str, str, str, str]] = []
    for item in raw_notes:
        title = Storage._validate_required_str(item.get("title", ""), "Note title")
        body = str(item.get("body", "")).strip()
        _, tags_str = Storage._serialize_tags(item.get("tags"))
        created_at = str(item.get("created_at") or now_iso)
        prepared_notes.append((title, body, tags_str, created_at))

    prepared_snippets: list[tuple[str, str, str, str, str]] = []
    for item in raw_snippets:
        title = Storage._validate_required_str(item.get("title", ""), "Snippet title")
        lang = Storage._validate_required_str(item.get("language", ""), "Snippet language").lower()
        code = str(item.get("code", ""))
        Storage._validate_required_str(code, "Snippet code")
        _, tags_str = Storage._serialize_tags(item.get("tags"))
        created_at = str(item.get("created_at") or now_iso)
        prepared_snippets.append((title, lang, code, tags_str, created_at))

    prepared_habits: list[tuple[int | None, str, int, str]] = []
    for item in raw_habits:
        name = Storage._validate_required_str(item.get("name", ""), "Habit name")
        target = Storage._validate_habit_target(item.get("target_per_week", 7))
        created_at = str(item.get("created_at") or now_iso)
        old_hid = item.get("id") if isinstance(item.get("id"), int) else None
        prepared_habits.append((old_hid, name, target, created_at))

    prepared_logs: list[tuple[int, str, str]] = []
    for item in raw_logs:
        raw_hid = item.get("habit_id")
        if isinstance(raw_hid, bool) or not isinstance(raw_hid, int):
            raise ValueError("Snapshot habit log entry must include an integer 'habit_id'.")
        logged_date = Storage._parse_iso_date(
            str(item.get("logged_date", "")), field_name="habit log date"
        )
        if logged_date is None:
            raise ValueError("Snapshot habit log entry must include 'logged_date'.")
        created_at = str(item.get("created_at") or now_iso)
        prepared_logs.append((raw_hid, logged_date, created_at))

    counts = {
        "tasks": 0,
        "sessions": 0,
        "notes": 0,
        "snippets": 0,
        "habits": 0,
        "habit_logs": 0,
        "skipped": 0,
    }
    existing_habits = {h.name.lower(): h.id for h in storage.list_habits()}
    habit_id_map: dict[int, int] = {}

    if dry_run:
        counts["tasks"] = len(prepared_tasks)
        counts["sessions"] = len(prepared_sessions)
        counts["notes"] = len(prepared_notes)
        counts["snippets"] = len(prepared_snippets)
        seen_names = set(existing_habits.keys())
        existing_log_pairs = {
            (log.habit_id, log.logged_date) for log in storage.list_habit_logs()
        }
        simulated_id = -1
        for old_hid, name, _, _ in prepared_habits:
            lowered = name.lower()
            if lowered in seen_names:
                counts["skipped"] += 1
                if old_hid is not None and lowered in existing_habits:
                    habit_id_map[old_hid] = existing_habits[lowered]
            else:
                counts["habits"] += 1
                seen_names.add(lowered)
                if old_hid is not None:
                    habit_id_map[old_hid] = simulated_id
                    simulated_id -= 1
        seen_logs = set(existing_log_pairs)
        for old_hid, logged_date, _ in prepared_logs:
            mapped_hid = habit_id_map.get(old_hid)
            if mapped_hid is None:
                counts["skipped"] += 1
                continue
            pair = (mapped_hid, logged_date)
            if pair in seen_logs:
                counts["skipped"] += 1
            else:
                seen_logs.add(pair)
                counts["habit_logs"] += 1
        counts["total_imported"] = sum(
            counts[k] for k in ("tasks", "sessions", "notes", "snippets", "habits", "habit_logs")
        )
        return counts

    task_id_map: dict[int, int] = {}
    existing_task_ids = {t.id for t in storage.list_tasks()}
    with storage._connect() as conn:
        for old_id, title, priority, status, tags_str, due_date, created_at, completed_at in prepared_tasks:
            cur = conn.execute(
                "INSERT INTO tasks (title, priority, status, tags, due_date, created_at, completed_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (title, priority, status, tags_str, due_date, created_at, completed_at),
            )
            new_id = int(cur.lastrowid)
            if old_id is not None:
                task_id_map[old_id] = new_id
            counts["tasks"] += 1

        for label, old_tid, duration, started_at, ended_at, norm_status in prepared_sessions:
            if old_tid is None:
                mapped_tid = None
            elif old_tid in task_id_map:
                mapped_tid = task_id_map[old_tid]
            elif entity == "sessions" and old_tid in existing_task_ids:
                mapped_tid = old_tid
            else:
                mapped_tid = None
            conn.execute(
                "INSERT INTO focus_sessions (label, task_id, duration_minutes, started_at, ended_at, status) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (label, mapped_tid, duration, started_at, ended_at, norm_status),
            )
            counts["sessions"] += 1

        for title, body, tags_str, created_at in prepared_notes:
            conn.execute(
                "INSERT INTO notes (title, body, tags, created_at) VALUES (?, ?, ?, ?)",
                (title, body, tags_str, created_at),
            )
            counts["notes"] += 1

        for title, lang, code, tags_str, created_at in prepared_snippets:
            conn.execute(
                "INSERT INTO snippets (title, language, code, tags, created_at) VALUES (?, ?, ?, ?, ?)",
                (title, lang, code, tags_str, created_at),
            )
            counts["snippets"] += 1

        for old_hid, name, target, created_at in prepared_habits:
            lowered = name.lower()
            if lowered in existing_habits:
                counts["skipped"] += 1
                if old_hid is not None:
                    habit_id_map[old_hid] = existing_habits[lowered]
                continue
            cur = conn.execute(
                "INSERT INTO habits (name, target_per_week, created_at) VALUES (?, ?, ?)",
                (name, target, created_at),
            )
            new_hid = int(cur.lastrowid)
            existing_habits[lowered] = new_hid
            if old_hid is not None:
                habit_id_map[old_hid] = new_hid
            counts["habits"] += 1

        for old_hid, logged_date, created_at in prepared_logs:
            mapped_hid = habit_id_map.get(old_hid)
            if mapped_hid is None:
                counts["skipped"] += 1
                continue
            cur = conn.execute(
                "INSERT OR IGNORE INTO habit_logs (habit_id, logged_date, created_at) VALUES (?, ?, ?)",
                (mapped_hid, logged_date, created_at),
            )
            if cur.rowcount > 0:
                counts["habit_logs"] += 1
            else:
                counts["skipped"] += 1

    counts["total_imported"] = sum(
        counts[k] for k in ("tasks", "sessions", "notes", "snippets", "habits", "habit_logs")
    )
    return counts
