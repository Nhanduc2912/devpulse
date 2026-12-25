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
    DailyStats,
    HabitProgress,
    PriorityBreakdown,
    TagActivitySummary,
    TagFocusSummary,
    TaskFocusSummary,
    TrendStats,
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
