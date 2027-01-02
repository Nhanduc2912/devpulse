"""Command-line interface for DevPulse."""

from __future__ import annotations

import argparse
from dataclasses import asdict
import json
import webbrowser
from pathlib import Path
from typing import Callable, Sequence

from devpulse import __version__
from devpulse.analytics import (
    build_dashboard_summary,
    build_standup_report,
    compute_activity_heatmap,
    compute_backlog_health,
    compute_daily_stats,
    compute_focus_by_tag,
    compute_focus_by_task,
    compute_focus_distribution,
    compute_focus_overview,
    compute_habit_progress,
    compute_period_comparison,
    compute_priority_breakdown,
    compute_tag_breakdown,
    compute_trend_stats,
    compute_vault_stats,
    compute_velocity_stats,
    compute_weekday_breakdown,
    compute_weekly_stats,
)
from devpulse.completion import SUPPORTED_SHELLS, generate_completion
from devpulse.config import Config
from devpulse.export import (
    SUPPORTED_ENTITIES,
    SUPPORTED_FORMATS,
    export_activity_heatmap,
    export_backlog_health,
    export_focus_distribution,
    export_focus_overview,
    export_focus_summary,
    export_habit_progress,
    export_period_comparison,
    export_priority_breakdown,
    export_snapshot,
    export_standup_report,
    export_stats,
    export_tag_breakdown,
    export_tag_focus,
    export_vault_stats,
    export_velocity_report,
    export_weekday_breakdown,
    import_snapshot,
)
from devpulse.formatting import render_progress_bar, render_table, supports_color
from devpulse.server import create_server
from devpulse.storage import _UNSET, Storage


def build_parser() -> argparse.ArgumentParser:
    """Create the root CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="devpulse",
        description="DevPulse: modular developer productivity CLI.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    task_parser = subparsers.add_parser("task", help="Manage developer tasks.")
    task_sub = task_parser.add_subparsers(dest="task_action", required=True)

    add_cmd = task_sub.add_parser("add", help="Add a new task.")
    add_cmd.add_argument("title", help="Task title.")
    add_cmd.add_argument(
        "--priority",
        choices=["low", "medium", "high"],
        default="medium",
        help="Task priority level.",
    )
    add_cmd.add_argument(
        "--tags",
        default="",
        help="Comma-separated task tags.",
    )
    add_cmd.add_argument(
        "--due",
        default=None,
        help="Optional due date in YYYY-MM-DD format.",
    )

    list_cmd = task_sub.add_parser("list", help="List tasks.")
    list_cmd.add_argument(
        "--status",
        choices=["todo", "done"],
        default=None,
        help="Filter tasks by status.",
    )
    list_cmd.add_argument(
        "--priority",
        choices=["low", "medium", "high"],
        default=None,
        help="Filter tasks by priority.",
    )
    _add_sort_option(
        list_cmd,
        ["newest", "oldest", "priority", "due", "completed", "title"],
        "Sort order for task listing.",
    )
    list_cmd.add_argument(
        "--completed-since",
        default=None,
        help="Include tasks completed on or after YYYY-MM-DD.",
    )
    list_cmd.add_argument(
        "--completed-until",
        default=None,
        help="Include tasks completed on or before YYYY-MM-DD.",
    )
    list_cmd.add_argument(
        "--overdue",
        action="store_true",
        help="Show only overdue open tasks.",
    )
    list_cmd.add_argument(
        "--due-soon",
        nargs="?",
        const=7,
        type=int,
        default=None,
        metavar="DAYS",
        help="Show open tasks due within DAYS (default: 7).",
    )
    list_cmd.add_argument(
        "--no-due",
        action="store_true",
        help="Show only tasks without a due date.",
    )
    list_cmd.add_argument(
        "--due-today",
        action="store_true",
        help="Show only open tasks due today.",
    )
    list_cmd.add_argument(
        "--stale",
        nargs="?",
        const=14,
        type=int,
        default=None,
        metavar="DAYS",
        help="Show open tasks created at least DAYS ago (default: 14).",
    )
    _add_tagged_list_options(
        list_cmd,
        entity="tasks",
        search_help="Search tasks by title or tag.",
        date_label="tasks created",
        table_help="Render tasks as an aligned table.",
    )

    done_cmd = task_sub.add_parser("done", help="Mark a task as completed.")
    done_cmd.add_argument("task_id", type=int, help="Numeric task ID.")

    show_cmd = task_sub.add_parser(
        "show", help="Show full task details and linked focus time."
    )
    show_cmd.add_argument("task_id", type=int, help="Numeric task ID.")

    reopen_cmd = task_sub.add_parser("reopen", help="Reopen a completed task.")
    reopen_cmd.add_argument("task_id", type=int, help="Numeric task ID.")

    edit_cmd = task_sub.add_parser("edit", help="Edit an existing task.")
    edit_cmd.add_argument("task_id", type=int, help="Numeric task ID.")
    edit_cmd.add_argument("--title", default=None, help="New task title.")
    edit_cmd.add_argument(
        "--priority",
        choices=["low", "medium", "high"],
        default=None,
        help="New task priority level.",
    )
    edit_cmd.add_argument(
        "--tags",
        default=None,
        help="Replacement comma-separated tags (use empty string to clear).",
    )
    edit_cmd.add_argument(
        "--due",
        default=None,
        help="New due date in YYYY-MM-DD format.",
    )
    edit_cmd.add_argument(
        "--clear-due",
        action="store_true",
        help="Clear the task due date.",
    )

    rm_cmd = task_sub.add_parser("rm", help="Delete a task.")
    rm_cmd.add_argument("task_id", type=int, help="Numeric task ID.")

    clear_done_cmd = task_sub.add_parser("clear-done", help="Delete all completed tasks.")
    clear_done_cmd.add_argument(
        "--before",
        default=None,
        help="Only clear tasks completed on or before YYYY-MM-DD.",
    )

    timer_parser = subparsers.add_parser("timer", help="Manage focus timer sessions.")
    timer_sub = timer_parser.add_subparsers(dest="timer_action", required=True)

    timer_start = timer_sub.add_parser("start", help="Start a focus timer session.")
    timer_start.add_argument("label", help="Focus session label.")
    timer_start.add_argument(
        "--minutes",
        type=int,
        default=25,
        help="Planned duration in minutes (default: 25).",
    )
    timer_start.add_argument(
        "--task-id",
        type=int,
        default=None,
        help="Optional linked task ID.",
    )

    timer_stop = timer_sub.add_parser("stop", help="Stop the active focus session.")
    timer_stop.add_argument(
        "--completed",
        action="store_true",
        help="Mark the session as completed.",
    )
    timer_stop.add_argument(
        "--minutes",
        type=int,
        default=None,
        help="Actual completed duration in minutes.",
    )

    timer_log = timer_sub.add_parser("log", help="Log a completed focus session.")
    timer_log.add_argument("label", help="Focus session label.")
    timer_log.add_argument(
        "--minutes",
        type=int,
        default=25,
        help="Session duration in minutes (default: 25).",
    )
    timer_log.add_argument(
        "--task-id",
        type=int,
        default=None,
        help="Optional linked task ID.",
    )
    timer_log.add_argument(
        "--date",
        default=None,
        help="Optional session date in YYYY-MM-DD format (default: today UTC).",
    )

    timer_list = timer_sub.add_parser("list", help="List recent focus sessions.")
    timer_list.add_argument(
        "--limit",
        type=int,
        default=20,
        help="Maximum sessions to display (default: 20).",
    )
    timer_list.add_argument(
        "--status",
        choices=["running", "completed", "stopped"],
        default=None,
        help="Filter sessions by status.",
    )
    timer_list.add_argument(
        "--task-id",
        type=int,
        default=None,
        help="Filter sessions linked to a task ID.",
    )
    timer_list.add_argument(
        "--unlinked",
        action="store_true",
        help="Show only sessions not linked to a task.",
    )
    _add_sort_option(
        timer_list,
        ["newest", "oldest", "longest"],
        "Sort order for focus sessions (default: newest).",
    )
    timer_list.add_argument(
        "--min-minutes",
        type=int,
        default=None,
        help="Filter focus sessions with duration at least N minutes.",
    )
    timer_list.add_argument(
        "--max-minutes",
        type=int,
        default=None,
        help="Filter focus sessions with duration at most N minutes.",
    )
    timer_list.add_argument(
        "--search",
        default=None,
        help="Search focus sessions by label.",
    )
    _add_date_range_options(timer_list, "sessions")
    _add_table_option(timer_list, "Render sessions as an aligned table.")

    timer_show = timer_sub.add_parser("show", help="Show focus session details.")
    timer_show.add_argument("session_id", type=int, help="Numeric session ID.")

    timer_sub.add_parser("status", help="Show the currently active focus session.")

    timer_edit = timer_sub.add_parser("edit", help="Edit a focus session.")
    timer_edit.add_argument("session_id", type=int, help="Numeric session ID.")
    timer_edit.add_argument("--label", default=None, help="New session label.")
    timer_edit.add_argument(
        "--minutes",
        type=int,
        default=None,
        help="New duration in minutes.",
    )
    timer_edit.add_argument(
        "--task-id",
        type=int,
        default=None,
        help="Link session to a task ID.",
    )
    timer_edit.add_argument(
        "--clear-task",
        action="store_true",
        help="Unlink any associated task ID.",
    )

    timer_rm = timer_sub.add_parser("rm", help="Delete a focus session.")
    timer_rm.add_argument("session_id", type=int, help="Numeric session ID.")

    timer_sub.add_parser("clear-stopped", help="Delete all stopped focus sessions.")

    note_parser = subparsers.add_parser("note", help="Manage quick notes and journal.")
    note_sub = note_parser.add_subparsers(dest="note_action", required=True)

    note_add = note_sub.add_parser("add", help="Add a quick note.")
    note_add.add_argument("title", help="Note title.")
    note_add.add_argument("--body", default="", help="Markdown or plain-text note body.")
    note_add.add_argument("--tags", default="", help="Comma-separated note tags.")

    note_list = note_sub.add_parser("list", help="List notes.")
    _add_sort_option(
        note_list,
        ["newest", "oldest", "title"],
        "Sort order for note listing (default: newest).",
    )
    _add_tagged_list_options(
        note_list,
        entity="notes",
        search_help="Search notes by title, body, or tags.",
        date_label="notes created",
        table_help="Render notes as an aligned table.",
    )

    note_search = note_sub.add_parser("search", help="Search notes.")
    note_search.add_argument("query", help="Search query for note title, body, or tags.")
    note_search.add_argument("--tag", default=None, help="Optional tag filter.")
    _add_table_option(note_search, "Render matching notes as an aligned table.")

    note_show = note_sub.add_parser("show", help="Show full note details.")
    note_show.add_argument("note_id", type=int, help="Numeric note ID.")

    note_edit = note_sub.add_parser("edit", help="Edit an existing note.")
    note_edit.add_argument("note_id", type=int, help="Numeric note ID.")
    note_edit.add_argument("--title", default=None, help="New note title.")
    note_edit.add_argument("--body", default=None, help="New note body.")
    note_edit.add_argument(
        "--tags",
        default=None,
        help="Replacement comma-separated tags (use empty string to clear).",
    )

    note_rm = note_sub.add_parser("rm", help="Delete a note.")
    note_rm.add_argument("note_id", type=int, help="Numeric note ID.")

    snippet_parser = subparsers.add_parser("snippet", help="Manage code snippet vault.")
    snippet_sub = snippet_parser.add_subparsers(dest="snippet_action", required=True)

    snippet_add = snippet_sub.add_parser("add", help="Save a code snippet.")
    snippet_add.add_argument("title", help="Snippet title.")
    snippet_add.add_argument("--lang", required=True, help="Programming language.")
    snippet_add.add_argument("--code", required=True, help="Snippet source code.")
    snippet_add.add_argument("--tags", default="", help="Comma-separated snippet tags.")

    snippet_list = snippet_sub.add_parser("list", help="List saved snippets.")
    snippet_list.add_argument("--lang", default=None, help="Filter by language.")
    _add_sort_option(
        snippet_list,
        ["newest", "oldest", "title", "language"],
        "Sort order for snippet listing (default: newest).",
    )
    _add_tagged_list_options(
        snippet_list,
        entity="snippets",
        search_help="Search title, code, or tags.",
        date_label="snippets created",
        table_help="Render snippets as an aligned table.",
    )

    snippet_get = snippet_sub.add_parser("get", help="Print a saved snippet.")
    snippet_get.add_argument("snippet_id", type=int, help="Numeric snippet ID.")
    snippet_get.add_argument(
        "--raw",
        action="store_true",
        help="Print only the raw snippet code without metadata header.",
    )

    snippet_edit = snippet_sub.add_parser("edit", help="Edit a saved snippet.")
    snippet_edit.add_argument("snippet_id", type=int, help="Numeric snippet ID.")
    snippet_edit.add_argument("--title", default=None, help="New snippet title.")
    snippet_edit.add_argument("--lang", default=None, help="New programming language.")
    snippet_edit.add_argument("--code", default=None, help="New snippet source code.")
    snippet_edit.add_argument(
        "--tags",
        default=None,
        help="Replacement comma-separated tags (use empty string to clear).",
    )

    snippet_langs = snippet_sub.add_parser("langs", help="Show snippet counts by language.")
    _add_table_option(snippet_langs, "Render language counts as an aligned table.")

    snippet_rm = snippet_sub.add_parser("rm", help="Delete a snippet.")
    snippet_rm.add_argument("snippet_id", type=int, help="Numeric snippet ID.")

    habit_parser = subparsers.add_parser("habit", help="Manage daily habits and streaks.")
    habit_sub = habit_parser.add_subparsers(dest="habit_action", required=True)

    habit_add = habit_sub.add_parser("add", help="Add a tracked habit.")
    habit_add.add_argument("name", help="Habit name.")
    habit_add.add_argument(
        "--target",
        type=int,
        default=7,
        help="Target check-ins per week (1-7, default: 7).",
    )

    habit_list = habit_sub.add_parser("list", help="List tracked habits.")
    habit_list.add_argument(
        "--search",
        default=None,
        help="Search habits by name.",
    )
    _add_sort_option(
        habit_list,
        ["id", "newest", "name", "target"],
        "Sort order for habit listing (default: id).",
        default="id",
    )
    _add_pending_habit_options(
        habit_list, "Show only habits not yet checked in on the reference date."
    )
    _add_table_option(habit_list, "Render habits as an aligned table.")

    habit_check = habit_sub.add_parser("check", help="Check in a habit for today or a date.")
    habit_check.add_argument("habit_id", type=int, help="Numeric habit ID.")
    _add_check_date_option(habit_check)

    habit_check_all = habit_sub.add_parser(
        "check-all", help="Check in all pending habits for today or a date."
    )
    _add_check_date_option(habit_check_all)

    habit_show = habit_sub.add_parser("show", help="Show habit details and streak stats.")
    habit_show.add_argument("habit_id", type=int, help="Numeric habit ID.")
    _add_as_of_option(habit_show, "Optional reference date in YYYY-MM-DD format.")

    habit_uncheck = habit_sub.add_parser(
        "uncheck", help="Remove a habit check-in for today or a date."
    )
    habit_uncheck.add_argument("habit_id", type=int, help="Numeric habit ID.")
    _add_check_date_option(habit_uncheck)

    habit_uncheck_all = habit_sub.add_parser(
        "uncheck-all", help="Remove check-ins for all habits on today or a date."
    )
    _add_check_date_option(habit_uncheck_all)

    habit_edit = habit_sub.add_parser("edit", help="Edit a tracked habit.")
    habit_edit.add_argument("habit_id", type=int, help="Numeric habit ID.")
    habit_edit.add_argument("--name", default=None, help="New habit name.")
    habit_edit.add_argument(
        "--target",
        type=int,
        default=None,
        help="New target check-ins per week (1-7).",
    )

    habit_streak = habit_sub.add_parser("streak", help="Show habit streaks.")
    habit_streak.add_argument(
        "habit_id",
        nargs="?",
        type=int,
        default=None,
        help="Optional numeric habit ID.",
    )
    habit_streak.add_argument(
        "--search",
        default=None,
        help="Search habits by name.",
    )
    _add_sort_option(
        habit_streak,
        ["id", "newest", "name", "target", "streak"],
        "Sort order for habit streaks (default: id).",
        default="id",
    )
    _add_pending_habit_options(
        habit_streak, "Show only habits not yet checked in on the reference date."
    )
    _add_table_option(habit_streak, "Render habit streaks as an aligned table.")

    habit_logs = habit_sub.add_parser(
        "logs", help="List recent check-in logs for a habit."
    )
    habit_logs.add_argument("habit_id", type=int, help="Numeric habit ID.")
    habit_logs.add_argument(
        "--limit",
        type=int,
        default=20,
        help="Maximum check-in logs to display (default: 20).",
    )
    _add_date_range_options(habit_logs, "check-ins")
    _add_table_option(habit_logs, "Render check-in logs as an aligned table.")

    habit_rm = habit_sub.add_parser("rm", help="Delete a habit.")
    habit_rm.add_argument("habit_id", type=int, help="Numeric habit ID.")

    stats_parser = subparsers.add_parser("stats", help="View productivity summaries.")
    stats_sub = stats_parser.add_subparsers(dest="stats_action", required=True)

    stats_daily = stats_sub.add_parser("daily", help="Show daily productivity stats.")
    stats_daily.add_argument(
        "--date",
        default=None,
        help="Target date in YYYY-MM-DD format (default: today UTC).",
    )

    stats_weekly = stats_sub.add_parser("weekly", help="Show 7-day productivity summary.")
    _add_end_date_option(stats_weekly)
    stats_weekly.add_argument(
        "--breakdown",
        action="store_true",
        help="Include per-day breakdown table.",
    )

    stats_trends = stats_sub.add_parser(
        "trends", help="Show multi-day productivity trend series."
    )
    stats_trends.add_argument(
        "--days",
        type=int,
        default=14,
        help="Number of days in trend window (1-90, default: 14).",
    )
    _add_end_date_option(stats_trends)
    _add_table_option(stats_trends, "Include per-day breakdown table.")

    stats_focus = stats_sub.add_parser(
        "focus", help="Show completed focus time grouped by task."
    )
    stats_focus.add_argument(
        "--days",
        type=int,
        default=None,
        help="Optional lookback window in days (1-365).",
    )
    _add_end_date_option(stats_focus)
    stats_focus.add_argument(
        "--by-tag",
        action="store_true",
        help="Group completed focus time by linked task tag instead of task.",
    )
    stats_focus.add_argument(
        "--summary",
        action="store_true",
        help="Show aggregate focus session overview metrics.",
    )
    stats_focus.add_argument(
        "--distribution",
        action="store_true",
        help="Group completed focus sessions by duration tier.",
    )
    _add_table_option(stats_focus, "Render focus breakdown as an aligned table.")
    _add_export_options(
        stats_focus,
        format_help="Optional structured export format (json, csv, md).",
        output_help="Optional output file path (used with --format).",
    )

    _add_as_of_stats_parser(
        stats_sub,
        "priorities",
        "Show open, done, and overdue task counts by priority.",
        table_help="Render priority breakdown as an aligned table.",
    )
    _add_as_of_stats_parser(
        stats_sub,
        "habits",
        "Show weekly goal progress for tracked habits.",
        table_help="Render habit progress as an aligned table.",
    )

    stats_tags = stats_sub.add_parser(
        "tags", help="Show cross-entity item counts and focus time by tag."
    )
    stats_tags.add_argument(
        "--days",
        type=int,
        default=None,
        help="Optional lookback window in days (1-365) for focus minutes.",
    )
    _add_end_date_option(stats_tags)
    _add_table_option(stats_tags, "Render tag breakdown as an aligned table.")
    _add_export_options(
        stats_tags,
        format_help="Optional structured export format (json, csv, md).",
        output_help="Optional output file path (used with --format).",
    )

    _add_windowed_stats_parser(
        stats_sub,
        "activity",
        "Show daily activity heatmap summary.",
        days_help="Number of days in activity window (1-365, default: 30).",
        table_help="Render activity heatmap as an aligned table.",
    )
    _add_windowed_stats_parser(
        stats_sub,
        "weekdays",
        "Show productivity breakdown by day of week.",
        days_help="Number of days in weekday window (1-365, default: 30).",
        table_help="Render weekday breakdown as an aligned table.",
    )

    stats_compare = stats_sub.add_parser(
        "compare", help="Compare current N-day productivity against the prior N days."
    )
    stats_compare.add_argument(
        "--days",
        type=int,
        default=7,
        help="Number of days per comparison window (1-90, default: 7).",
    )
    _add_end_date_option(stats_compare)
    _add_table_option(stats_compare, "Render period comparison as an aligned table.")
    _add_export_options(
        stats_compare,
        format_help="Optional structured export format (json, csv, md).",
        output_help="Optional output file path (used with --format).",
    )

    stats_backlog = _add_as_of_stats_parser(
        stats_sub,
        "backlog",
        "Show task backlog health and lead-time metrics.",
        table_help="Render backlog health as an aligned table.",
    )
    stats_backlog.add_argument(
        "--stale-days",
        type=int,
        default=14,
        help="Age threshold in days for stale open tasks (1-365, default: 14).",
    )

    stats_velocity = stats_sub.add_parser(
        "velocity", help="Show multi-week throughput and lead-time velocity."
    )
    stats_velocity.add_argument(
        "--weeks",
        type=int,
        default=6,
        help="Number of 7-day weeks in velocity window (1-26, default: 6).",
    )
    _add_end_date_option(stats_velocity)
    _add_table_option(stats_velocity, "Render weekly velocity as an aligned table.")
    _add_export_options(
        stats_velocity,
        format_help="Optional structured export format (json, csv, md).",
        output_help="Optional output file path (used with --format).",
    )

    _add_windowed_stats_parser(
        stats_sub,
        "vault",
        "Show knowledge vault totals, recent additions, and snippet languages.",
        days_help="Number of days in vault activity window (1-365, default: 30).",
        table_help="Render vault stats as an aligned table.",
    )

    stats_export = stats_sub.add_parser("export", help="Export daily, weekly, or trend stats.")
    stats_export.add_argument(
        "--period",
        choices=["daily", "weekly", "trends"],
        default="weekly",
        help="Stats window to export (default: weekly).",
    )
    stats_export.add_argument(
        "--days",
        type=int,
        default=14,
        help="Trend window days when --period is trends (default: 14).",
    )
    stats_export.add_argument(
        "--date",
        default=None,
        help="Target date (daily) or end date (weekly) in YYYY-MM-DD format.",
    )
    _add_export_options(
        stats_export,
        default_format="json",
        format_help="Output format (default: json).",
        output_help="Optional output file path.",
    )

    export_parser = subparsers.add_parser("export", help="Export DevPulse data.")
    export_parser.add_argument(
        "--entity",
        choices=list(SUPPORTED_ENTITIES),
        default="all",
        help="Entity subset to export (default: all).",
    )
    _add_export_options(
        export_parser,
        default_format="json",
        format_help="Export format (default: json).",
        output_help="Optional output file path.",
    )

    import_parser = subparsers.add_parser(
        "import", help="Import DevPulse records from a JSON backup."
    )
    import_parser.add_argument("file", help="Path to a JSON snapshot backup file.")
    import_parser.add_argument(
        "--entity",
        choices=list(SUPPORTED_ENTITIES),
        default="all",
        help="Entity subset to import (default: all).",
    )
    import_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate and preview import counts without writing to the database.",
    )
    import_parser.add_argument(
        "--json",
        action="store_true",
        help="Print import summary as JSON.",
    )

    completion_parser = subparsers.add_parser(
        "completion", help="Print shell completion script."
    )
    completion_parser.add_argument(
        "shell",
        choices=list(SUPPORTED_SHELLS),
        help="Target shell.",
    )

    serve_parser = subparsers.add_parser(
        "serve", help="Start the local DevPulse web dashboard server."
    )
    serve_parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Bind host address (default: 127.0.0.1).",
    )
    serve_parser.add_argument(
        "--port",
        type=int,
        default=8420,
        help="Bind TCP port (default: 8420).",
    )
    serve_parser.add_argument(
        "--open",
        action="store_true",
        help="Open the dashboard URL in the default browser.",
    )
    serve_parser.add_argument(
        "--quiet",
        action="store_true",
        help="Suppress HTTP request access logs.",
    )

    summary_parser = subparsers.add_parser(
        "summary", help="Show a daily productivity snapshot."
    )
    summary_parser.add_argument(
        "--date",
        default=None,
        help="Target date in YYYY-MM-DD format (default: today UTC).",
    )
    summary_parser.add_argument(
        "--json",
        action="store_true",
        help="Print summary payload as JSON.",
    )

    standup_parser = subparsers.add_parser(
        "standup", help="Generate a daily standup digest."
    )
    standup_parser.add_argument(
        "--date",
        default=None,
        help="Target date in YYYY-MM-DD format (default: today UTC).",
    )
    _add_export_options(
        standup_parser,
        default_format="md",
        format_help="Output format (default: md).",
        output_help="Optional output file path.",
    )

    tags_parser = subparsers.add_parser("tags", help="Show tag usage counts.")
    tags_parser.add_argument(
        "--entity",
        choices=["all", "tasks", "notes", "snippets"],
        default="all",
        help="Entity scope for tag counts (default: all).",
    )
    _add_table_option(tags_parser, "Render tag counts as an aligned table.")
    tags_parser.add_argument(
        "--rename",
        nargs=2,
        metavar=("OLD", "NEW"),
        default=None,
        help="Rename a tag across tasks, notes, and snippets.",
    )
    tags_parser.add_argument(
        "--remove",
        metavar="TAG",
        default=None,
        help="Remove a tag from all tasks, notes, and snippets.",
    )

    search_parser = subparsers.add_parser(
        "search", help="Search across tasks, notes, snippets, and habits."
    )
    search_parser.add_argument("query", help="Search query string.")
    search_parser.add_argument(
        "--entity",
        choices=["all", "tasks", "notes", "snippets", "habits"],
        default="all",
        help="Entity scope to search (default: all).",
    )
    search_parser.add_argument(
        "--json",
        action="store_true",
        help="Print search results as JSON.",
    )
    _add_table_option(search_parser, "Render matching items as an aligned table.")

    return parser


def _add_tagged_list_options(
    parser: argparse.ArgumentParser,
    *,
    entity: str,
    search_help: str,
    date_label: str,
    table_help: str,
) -> None:
    parser.add_argument("--tag", default=None, help=f"Filter {entity} by tag.")
    parser.add_argument(
        "--untagged",
        action="store_true",
        help=f"Show only {entity} without tags.",
    )
    parser.add_argument("--search", default=None, help=search_help)
    _add_date_range_options(parser, date_label)
    _add_table_option(parser, table_help)


def _add_date_range_options(
    parser: argparse.ArgumentParser, entity_label: str
) -> None:
    parser.add_argument(
        "--since",
        default=None,
        help=f"Include {entity_label} on or after YYYY-MM-DD.",
    )
    parser.add_argument(
        "--until",
        default=None,
        help=f"Include {entity_label} on or before YYYY-MM-DD.",
    )


def _add_table_option(parser: argparse.ArgumentParser, help_text: str) -> None:
    parser.add_argument(
        "--table",
        action="store_true",
        help=help_text,
    )


def _add_sort_option(
    parser: argparse.ArgumentParser,
    choices: Sequence[str],
    help_text: str,
    *,
    default: str = "newest",
) -> None:
    parser.add_argument(
        "--sort",
        choices=list(choices),
        default=default,
        help=help_text,
    )


def _add_check_date_option(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--date",
        default=None,
        help="Optional check-in date in YYYY-MM-DD format.",
    )


def _add_end_date_option(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--end-date",
        default=None,
        help="Window end date in YYYY-MM-DD format (default: today UTC).",
    )


def _add_as_of_option(
    parser: argparse.ArgumentParser,
    help_text: str = "Optional reference date in YYYY-MM-DD format (default: today UTC).",
) -> None:
    parser.add_argument(
        "--as-of",
        default=None,
        help=help_text,
    )


def _add_pending_habit_options(
    parser: argparse.ArgumentParser, pending_help: str
) -> None:
    parser.add_argument("--pending", action="store_true", help=pending_help)
    _add_as_of_option(parser, "Optional reference date in YYYY-MM-DD format.")


def _format_optional_days(days: float | int | None) -> str:
    return f"{days}d" if days is not None else "-"


def _add_export_options(
    parser: argparse.ArgumentParser,
    *,
    default_format: str | None = None,
    format_help: str,
    output_help: str,
) -> None:
    parser.add_argument(
        "--format",
        choices=list(SUPPORTED_FORMATS),
        default=default_format,
        help=format_help,
    )
    parser.add_argument(
        "--output",
        default=None,
        help=output_help,
    )


def _add_as_of_stats_parser(
    stats_sub: argparse._SubParsersAction[argparse.ArgumentParser],
    name: str,
    help_text: str,
    *,
    table_help: str,
) -> argparse.ArgumentParser:
    sub = stats_sub.add_parser(name, help=help_text)
    _add_as_of_option(sub)
    _add_table_option(sub, table_help)
    _add_export_options(
        sub,
        format_help="Optional structured export format (json, csv, md).",
        output_help="Optional output file path (used with --format).",
    )
    return sub


def _add_windowed_stats_parser(
    stats_sub: argparse._SubParsersAction[argparse.ArgumentParser],
    name: str,
    help_text: str,
    *,
    days_help: str,
    table_help: str,
) -> argparse.ArgumentParser:
    sub = stats_sub.add_parser(name, help=help_text)
    sub.add_argument("--days", type=int, default=30, help=days_help)
    _add_end_date_option(sub)
    _add_table_option(sub, table_help)
    _add_export_options(
        sub,
        format_help="Optional structured export format (json, csv, md).",
        output_help="Optional output file path (used with --format).",
    )
    return sub


def _format_signed_delta(delta: int) -> str:
    return f"+{delta}" if delta > 0 else str(delta)


def _format_change_pct(pct: float | None, *, fallback: str = "-") -> str:
    if pct is None:
        return fallback
    return f"{'+' if pct > 0 else ''}{pct}%"


def _format_tags(tags: tuple[str, ...]) -> str:
    return f" [{', '.join(tags)}]" if tags else ""


def _format_task_meta(tags: tuple[str, ...], due_date: str | None) -> str:
    parts: list[str] = []
    if tags:
        parts.append(f"[{', '.join(tags)}]")
    if due_date:
        parts.append(f"(due: {due_date})")
    return (" " + " ".join(parts)) if parts else ""


def _print_table(headers: Sequence[str], rows: Sequence[Sequence[object]]) -> None:
    print(render_table(headers, rows, use_color=supports_color()))


def _print_count_list(
    counts: Sequence[tuple[str, int]],
    headers: tuple[str, str],
    *,
    use_table: bool,
    empty_message: str,
) -> int:
    if not counts:
        print(empty_message)
        return 0
    if use_table:
        _print_table(headers, [[key, count] for key, count in counts])
        return 0
    for key, count in counts:
        print(f"{key}: {count}")
    return 0


def _emit_export_result(
    content: str, fmt: str, label: str, output_path: Path | None
) -> int:
    if output_path is not None:
        print(f"Exported {fmt} {label} to {output_path}.")
    else:
        print(content, end="")
    return 0


def _require_any_update(*values: object) -> bool:
    if any(val is not None and val is not False for val in values):
        return True
    print("Error: Specify at least one field to update.")
    return False


def _delete_resource(
    deleter: Callable[[int], bool], item_id: int, label: str
) -> int:
    if deleter(item_id):
        print(f"Deleted {label} #{item_id}.")
        return 0
    print(f"{label[0].upper()}{label[1:]} #{item_id} not found.")
    return 1


def _print_clear_result(removed: int, singular: str) -> int:
    if removed == 0:
        print(f"No {singular}s to clear.")
    else:
        noun = singular if removed == 1 else f"{singular}s"
        print(f"Cleared {removed} {noun}.")
    return 0


def _handle_task(args: argparse.Namespace, storage: Storage) -> int:
    if args.task_action == "add":
        try:
            task = storage.add_task(
                args.title,
                priority=args.priority,
                tags=args.tags,
                due_date=args.due,
            )
        except ValueError as exc:
            print(f"Error: {exc}")
            return 1
        meta = _format_task_meta(task.tags, task.due_date)
        print(f"[{task.id}] Added ({task.priority}): {task.title}{meta}")
        return 0
    if args.task_action == "list":
        try:
            tasks = storage.list_tasks(
                status=args.status,
                priority=args.priority,
                tag=args.tag,
                search=args.search,
                sort_by=args.sort,
                overdue=args.overdue,
                due_within=args.due_soon,
                untagged=args.untagged,
                since=args.since,
                until=args.until,
                no_due=args.no_due,
                due_today=args.due_today,
                stale_days=args.stale,
                completed_since=args.completed_since,
                completed_until=args.completed_until,
            )
        except ValueError as exc:
            print(f"Error: {exc}")
            return 1
        if not tasks:
            print("No tasks found.")
            return 0
        if args.table:
            rows = [
                [
                    task.id,
                    task.status,
                    task.priority,
                    task.title,
                    ", ".join(task.tags) or "-",
                    task.due_date or "-",
                ]
                for task in tasks
            ]
            _print_table(["ID", "Status", "Priority", "Title", "Tags", "Due"], rows)
            return 0
        for task in tasks:
            mark = "x" if task.status == "done" else " "
            meta = _format_task_meta(task.tags, task.due_date)
            print(f"[{mark}] #{task.id} ({task.priority}) {task.title}{meta}")
        return 0
    if args.task_action == "done":
        if storage.complete_task(args.task_id):
            print(f"Completed task #{args.task_id}.")
            return 0
        print(f"Task #{args.task_id} not found or already completed.")
        return 1
    if args.task_action == "show":
        task = storage.get_task(args.task_id)
        if task is None:
            print(f"Task #{args.task_id} not found.")
            return 1
        linked = [
            s
            for s in storage.list_sessions(limit=100_000, task_id=task.id)
            if s.status == "completed"
        ]
        total_mins = sum(s.duration_minutes for s in linked)
        print(f"# Task #{task.id}: {task.title}")
        print(f"Status: {task.status} | Priority: {task.priority}")
        print(f"Created: {task.created_at}")
        if task.tags:
            print(f"Tags: {', '.join(task.tags)}")
        if task.due_date:
            print(f"Due: {task.due_date}")
        if task.completed_at:
            print(f"Completed: {task.completed_at}")
        print(f"Focus: {len(linked)} completed sessions ({total_mins}m)")
        return 0
    if args.task_action == "reopen":
        if storage.reopen_task(args.task_id):
            print(f"Reopened task #{args.task_id}.")
            return 0
        print(f"Task #{args.task_id} not found or not completed.")
        return 1
    if args.task_action == "edit":
        if args.due is not None and args.clear_due:
            print("Error: Cannot use --due and --clear-due together.")
            return 1
        if not _require_any_update(
            args.title, args.priority, args.tags, args.due, args.clear_due
        ):
            return 1
        try:
            task = storage.update_task(
                args.task_id,
                title=args.title if args.title is not None else _UNSET,
                priority=args.priority if args.priority is not None else _UNSET,
                tags=args.tags if args.tags is not None else _UNSET,
                due_date=(
                    None
                    if args.clear_due
                    else (args.due if args.due is not None else _UNSET)
                ),
            )
        except ValueError as exc:
            print(f"Error: {exc}")
            return 1
        if task is None:
            print(f"Task #{args.task_id} not found.")
            return 1
        meta = _format_task_meta(task.tags, task.due_date)
        print(f"[{task.id}] Updated ({task.priority}): {task.title}{meta}")
        return 0
    if args.task_action == "rm":
        return _delete_resource(storage.delete_task, args.task_id, "task")
    if args.task_action == "clear-done":
        try:
            removed = storage.clear_completed_tasks(before=args.before)
        except ValueError as exc:
            print(f"Error: {exc}")
            return 1
        return _print_clear_result(removed, "completed task")
    return 1


def _handle_timer(args: argparse.Namespace, storage: Storage) -> int:
    if args.timer_action == "start":
        try:
            session = storage.start_timer(
                args.label,
                duration_minutes=args.minutes,
                task_id=args.task_id,
            )
        except ValueError as exc:
            print(f"Error: {exc}")
            return 1
        print(
            f"Started focus session #{session.id}: {session.label} ({session.duration_minutes}m)"
        )
        return 0
    if args.timer_action == "stop":
        try:
            session = storage.stop_timer(
                completed=args.completed,
                actual_minutes=args.minutes,
            )
        except ValueError as exc:
            print(f"Error: {exc}")
            return 1
        if session is None:
            print("No active focus session.")
            return 1
        print(
            f"Stopped session #{session.id} ({session.status}): "
            f"{session.label} ({session.duration_minutes}m)"
        )
        return 0
    if args.timer_action == "log":
        try:
            session = storage.log_session(
                args.label,
                duration_minutes=args.minutes,
                task_id=args.task_id,
                on_date=args.date,
            )
        except ValueError as exc:
            print(f"Error: {exc}")
            return 1
        print(
            f"Logged session #{session.id}: {session.label} ({session.duration_minutes}m)"
        )
        return 0
    if args.timer_action == "status":
        session = storage.get_active_session()
        if session is None:
            print("No active focus session.")
            return 0
        print(
            f"Active session #{session.id}: {session.label} "
            f"({session.duration_minutes}m, started {session.started_at})"
        )
        return 0
    if args.timer_action == "list":
        try:
            sessions = storage.list_sessions(
                limit=args.limit,
                status=args.status,
                task_id=args.task_id,
                unlinked=args.unlinked,
                search=args.search,
                since=args.since,
                until=args.until,
                sort_by=args.sort,
                min_minutes=args.min_minutes,
                max_minutes=args.max_minutes,
            )
        except ValueError as exc:
            print(f"Error: {exc}")
            return 1
        if not sessions:
            print("No focus sessions found.")
            return 0
        if args.table:
            rows = [
                [
                    session.id,
                    session.status,
                    session.label,
                    session.duration_minutes,
                    f"#{session.task_id}" if session.task_id else "-",
                ]
                for session in sessions
            ]
            _print_table(["ID", "Status", "Label", "Minutes", "Task"], rows)
            return 0
        for session in sessions:
            task_note = f" [task #{session.task_id}]" if session.task_id else ""
            print(
                f"#{session.id} [{session.status}] {session.label} "
                f"({session.duration_minutes}m){task_note}"
            )
        return 0
    if args.timer_action == "show":
        session = storage.get_session(args.session_id)
        if session is None:
            print(f"Focus session #{args.session_id} not found.")
            return 1
        print(f"# Focus Session #{session.id}: {session.label}")
        print(f"Status: {session.status} | Duration: {session.duration_minutes}m")
        print(f"Started: {session.started_at}")
        if session.ended_at:
            print(f"Ended: {session.ended_at}")
        if session.task_id is not None:
            linked_task = storage.get_task(session.task_id)
            task_desc = (
                f"#{session.task_id} ({linked_task.title})"
                if linked_task is not None
                else f"#{session.task_id}"
            )
            print(f"Task: {task_desc}")
        return 0
    if args.timer_action == "edit":
        if args.task_id is not None and args.clear_task:
            print("Error: Cannot use --task-id and --clear-task together.")
            return 1
        if not _require_any_update(
            args.label, args.minutes, args.task_id, args.clear_task
        ):
            return 1
        try:
            session = storage.update_session(
                args.session_id,
                label=args.label if args.label is not None else _UNSET,
                duration_minutes=args.minutes if args.minutes is not None else _UNSET,
                task_id=(
                    None
                    if args.clear_task
                    else (args.task_id if args.task_id is not None else _UNSET)
                ),
            )
        except ValueError as exc:
            print(f"Error: {exc}")
            return 1
        if session is None:
            print(f"Focus session #{args.session_id} not found.")
            return 1
        task_note = f" [task #{session.task_id}]" if session.task_id else ""
        print(
            f"Updated session #{session.id}: {session.label} "
            f"({session.duration_minutes}m){task_note}"
        )
        return 0
    if args.timer_action == "rm":
        return _delete_resource(storage.delete_session, args.session_id, "focus session")
    if args.timer_action == "clear-stopped":
        return _print_clear_result(
            storage.clear_stopped_sessions(), "stopped focus session"
        )
    return 1


def _print_notes(notes: list[object], *, table: bool = False) -> None:
    if table:
        rows = [
            [note.id, note.title, ", ".join(note.tags) or "-", note.created_at]
            for note in notes
        ]
        _print_table(["ID", "Title", "Tags", "Created"], rows)
        return
    for note in notes:
        print(f"#{note.id} {note.title}{_format_tags(note.tags)} ({note.created_at})")


def _handle_note(args: argparse.Namespace, storage: Storage) -> int:
    if args.note_action == "add":
        try:
            note = storage.add_note(args.title, body=args.body, tags=args.tags)
        except ValueError as exc:
            print(f"Error: {exc}")
            return 1
        print(f"[{note.id}] Saved note: {note.title}{_format_tags(note.tags)}")
        return 0
    if args.note_action == "list":
        try:
            notes = storage.list_notes(
                tag=args.tag,
                search=args.search,
                untagged=args.untagged,
                since=args.since,
                until=args.until,
                sort_by=args.sort,
            )
        except ValueError as exc:
            print(f"Error: {exc}")
            return 1
        if not notes:
            print("No notes found.")
            return 0
        _print_notes(notes, table=args.table)
        return 0
    if args.note_action == "search":
        notes = storage.list_notes(tag=args.tag, search=args.query)
        if not notes:
            print("No matching notes found.")
            return 0
        _print_notes(notes, table=args.table)
        return 0
    if args.note_action == "show":
        note = storage.get_note(args.note_id)
        if note is None:
            print(f"Note #{args.note_id} not found.")
            return 1
        tag_str = f"Tags: {', '.join(note.tags)}\n" if note.tags else ""
        print(f"# {note.title} (#{note.id})\nCreated: {note.created_at}\n{tag_str}")
        if note.body:
            print(note.body)
        return 0
    if args.note_action == "edit":
        if not _require_any_update(args.title, args.body, args.tags):
            return 1
        try:
            note = storage.update_note(
                args.note_id,
                title=args.title if args.title is not None else _UNSET,
                body=args.body if args.body is not None else _UNSET,
                tags=args.tags if args.tags is not None else _UNSET,
            )
        except ValueError as exc:
            print(f"Error: {exc}")
            return 1
        if note is None:
            print(f"Note #{args.note_id} not found.")
            return 1
        print(f"[{note.id}] Updated note: {note.title}{_format_tags(note.tags)}")
        return 0
    if args.note_action == "rm":
        return _delete_resource(storage.delete_note, args.note_id, "note")
    return 1


def _handle_snippet(args: argparse.Namespace, storage: Storage) -> int:
    if args.snippet_action == "add":
        try:
            snippet = storage.add_snippet(
                args.title,
                language=args.lang,
                code=args.code,
                tags=args.tags,
            )
        except ValueError as exc:
            print(f"Error: {exc}")
            return 1
        print(
            f"[{snippet.id}] Saved snippet ({snippet.language}): "
            f"{snippet.title}{_format_tags(snippet.tags)}"
        )
        return 0
    if args.snippet_action == "list":
        try:
            snippets = storage.list_snippets(
                language=args.lang,
                tag=args.tag,
                search=args.search,
                untagged=args.untagged,
                since=args.since,
                until=args.until,
                sort_by=args.sort,
            )
        except ValueError as exc:
            print(f"Error: {exc}")
            return 1
        if not snippets:
            print("No snippets found.")
            return 0
        if args.table:
            rows = [
                [snippet.id, snippet.language, snippet.title, ", ".join(snippet.tags) or "-"]
                for snippet in snippets
            ]
            _print_table(["ID", "Language", "Title", "Tags"], rows)
            return 0
        for snippet in snippets:
            print(
                f"#{snippet.id} ({snippet.language}) {snippet.title}"
                f"{_format_tags(snippet.tags)}"
            )
        return 0
    if args.snippet_action == "get":
        snippet = storage.get_snippet(args.snippet_id)
        if snippet is None:
            print(f"Snippet #{args.snippet_id} not found.")
            return 1
        if args.raw:
            print(snippet.code)
            return 0
        tag_str = f"Tags: {', '.join(snippet.tags)}\n" if snippet.tags else ""
        print(f"# {snippet.title} ({snippet.language})\n{tag_str}{snippet.code}")
        return 0
    if args.snippet_action == "edit":
        if not _require_any_update(args.title, args.lang, args.code, args.tags):
            return 1
        try:
            snippet = storage.update_snippet(
                args.snippet_id,
                title=args.title if args.title is not None else _UNSET,
                language=args.lang if args.lang is not None else _UNSET,
                code=args.code if args.code is not None else _UNSET,
                tags=args.tags if args.tags is not None else _UNSET,
            )
        except ValueError as exc:
            print(f"Error: {exc}")
            return 1
        if snippet is None:
            print(f"Snippet #{args.snippet_id} not found.")
            return 1
        print(
            f"[{snippet.id}] Updated snippet ({snippet.language}): "
            f"{snippet.title}{_format_tags(snippet.tags)}"
        )
        return 0
    if args.snippet_action == "langs":
        return _print_count_list(
            storage.count_snippets_by_language(),
            ("Language", "Count"),
            use_table=args.table,
            empty_message="No snippets found.",
        )
    if args.snippet_action == "rm":
        return _delete_resource(storage.delete_snippet, args.snippet_id, "snippet")
    return 1


def _handle_habit(args: argparse.Namespace, storage: Storage) -> int:
    if args.habit_action == "add":
        try:
            habit = storage.add_habit(args.name, target_per_week=args.target)
        except ValueError as exc:
            print(f"Error: {exc}")
            return 1
        print(
            f"[{habit.id}] Added habit: {habit.name} (target: {habit.target_per_week}/week)"
        )
        return 0
    if args.habit_action == "list":
        try:
            if args.pending:
                habits = [
                    item.habit
                    for item in storage.list_habit_streaks(
                        as_of=args.as_of,
                        pending_only=True,
                        search=args.search,
                        sort_by=args.sort,
                    )
                ]
            else:
                habits = storage.list_habits(search=args.search, sort_by=args.sort)
        except ValueError as exc:
            print(f"Error: {exc}")
            return 1
        if not habits:
            print("No pending habits found." if args.pending else "No habits found.")
            return 0
        if args.table:
            rows = [
                [habit.id, habit.name, f"{habit.target_per_week}/week"]
                for habit in habits
            ]
            _print_table(["ID", "Habit", "Target"], rows)
            return 0
        for habit in habits:
            print(f"#{habit.id} {habit.name} (target: {habit.target_per_week}/week)")
        return 0
    if args.habit_action == "check":
        try:
            created, check_date = storage.check_habit(args.habit_id, on_date=args.date)
        except ValueError as exc:
            print(f"Error: {exc}")
            return 1
        verb = "Checked in" if created else "Already checked in"
        print(f"{verb} habit #{args.habit_id} for {check_date}.")
        return 0
    if args.habit_action == "check-all":
        try:
            checked, check_date = storage.check_all_habits(on_date=args.date)
        except ValueError as exc:
            print(f"Error: {exc}")
            return 1
        if checked == 0:
            print(f"No pending habits to check in for {check_date}.")
        else:
            noun = "habit" if checked == 1 else "habits"
            print(f"Checked in {checked} {noun} for {check_date}.")
        return 0
    if args.habit_action == "show":
        try:
            streak = storage.get_habit_streak(args.habit_id, as_of=args.as_of)
        except ValueError as exc:
            print(f"Error: {exc}")
            return 1
        habit = streak.habit
        today_flag = "yes" if streak.checked_today else "no"
        print(f"# Habit #{habit.id}: {habit.name}")
        print(f"Target: {habit.target_per_week}/week | Created: {habit.created_at}")
        print(
            f"Streak: current {streak.current_streak}d, longest {streak.longest_streak}d, "
            f"total {streak.total_checkins}"
        )
        print(
            f"This week: {streak.weekly_checkins}/{habit.target_per_week} "
            f"(checked today: {today_flag})"
        )
        if streak.last_checked_date:
            print(f"Last checked: {streak.last_checked_date}")
        return 0
    if args.habit_action == "uncheck":
        try:
            removed, check_date = storage.uncheck_habit(args.habit_id, on_date=args.date)
        except ValueError as exc:
            print(f"Error: {exc}")
            return 1
        msg = (
            f"Removed check-in for habit #{args.habit_id} on {check_date}."
            if removed
            else f"No check-in found for habit #{args.habit_id} on {check_date}."
        )
        print(msg)
        return 0
    if args.habit_action == "uncheck-all":
        try:
            removed, check_date = storage.uncheck_all_habits(on_date=args.date)
        except ValueError as exc:
            print(f"Error: {exc}")
            return 1
        if removed == 0:
            print(f"No habit check-ins to remove for {check_date}.")
        else:
            noun = "habit check-in" if removed == 1 else "habit check-ins"
            print(f"Removed {removed} {noun} for {check_date}.")
        return 0
    if args.habit_action == "streak":
        try:
            if args.habit_id is not None:
                single = storage.get_habit_streak(args.habit_id, as_of=args.as_of)
                matches_search = (
                    not args.search
                    or args.search.strip().lower() in single.habit.name.lower()
                )
                streaks = (
                    []
                    if ((args.pending and single.checked_today) or not matches_search)
                    else [single]
                )
            else:
                streaks = storage.list_habit_streaks(
                    as_of=args.as_of,
                    pending_only=args.pending,
                    search=args.search,
                    sort_by=args.sort,
                )
        except ValueError as exc:
            print(f"Error: {exc}")
            return 1
        if not streaks:
            print("No pending habits found." if args.pending else "No habits found.")
            return 0
        if args.table:
            rows = [
                [
                    item.habit.id,
                    item.habit.name,
                    f"{item.current_streak}d",
                    f"{item.longest_streak}d",
                    f"{item.weekly_checkins}/{item.habit.target_per_week}",
                    item.total_checkins,
                    "yes" if item.checked_today else "no",
                ]
                for item in streaks
            ]
            _print_table(
                ["ID", "Habit", "Current", "Longest", "Week", "Total", "Today"], rows
            )
            return 0
        for item in streaks:
            today_flag = "yes" if item.checked_today else "no"
            print(
                f"#{item.habit.id} {item.habit.name}: "
                f"current {item.current_streak}d, longest {item.longest_streak}d, "
                f"total {item.total_checkins} (today: {today_flag}) "
                f"[week: {item.weekly_checkins}/{item.habit.target_per_week}]"
            )
        return 0
    if args.habit_action == "edit":
        if not _require_any_update(args.name, args.target):
            return 1
        try:
            habit = storage.update_habit(
                args.habit_id,
                name=args.name if args.name is not None else _UNSET,
                target_per_week=args.target if args.target is not None else _UNSET,
            )
        except ValueError as exc:
            print(f"Error: {exc}")
            return 1
        if habit is None:
            print(f"Habit #{args.habit_id} not found.")
            return 1
        print(
            f"[{habit.id}] Updated habit: {habit.name} (target: {habit.target_per_week}/week)"
        )
        return 0
    if args.habit_action == "logs":
        habit = storage.get_habit(args.habit_id)
        if habit is None:
            print(f"Habit #{args.habit_id} not found.")
            return 1
        try:
            logs = storage.list_habit_logs(
                habit_id=args.habit_id,
                limit=args.limit,
                since=args.since,
                until=args.until,
            )
        except ValueError as exc:
            print(f"Error: {exc}")
            return 1
        if not logs:
            print(f"No check-in logs found for habit #{args.habit_id}.")
            return 0
        if args.table:
            rows = [[log.id, log.logged_date, log.created_at] for log in logs]
            _print_table(["ID", "Date", "Recorded At"], rows)
            return 0
        for log in logs:
            print(f"#{log.id} {log.logged_date} (recorded {log.created_at})")
        return 0
    if args.habit_action == "rm":
        return _delete_resource(storage.delete_habit, args.habit_id, "habit")
    return 1


def _print_stats_days_table(days: Sequence[object]) -> None:
    rows = [
        [
            day.date,
            day.tasks_completed,
            day.focus_minutes,
            day.notes_created,
            day.snippets_created,
            day.habit_checkins,
        ]
        for day in days
    ]
    print()
    _print_table(["Date", "Tasks Done", "Focus (m)", "Notes", "Snippets", "Habits"], rows)


def _print_stats_overview(header: str, stats: object, habit_line: str) -> None:
    print(header)
    print(f"  Tasks: {stats.tasks_completed} completed / {stats.tasks_created} created")
    print(f"  Focus: {stats.focus_sessions} sessions ({stats.focus_minutes}m)")
    print(f"  Notes: {stats.notes_created} | Snippets: {stats.snippets_created}")
    print(f"  {habit_line}")


def _maybe_export_stats(
    args: argparse.Namespace,
    payload: object,
    exporter: object,
    label: str,
) -> int | None:
    if args.format is None:
        return None
    output_path = Path(args.output) if args.output else None
    content = exporter(payload, fmt=args.format, output_path=output_path)  # type: ignore[operator]
    return _emit_export_result(content, args.format, label, output_path)


def _render_stats_items(
    items: Sequence[object],
    *,
    use_table: bool,
    headers: Sequence[str],
    row_builder: object,
    line_builder: object,
    empty_message: str | None = None,
) -> int:
    if not items and empty_message is not None:
        print(empty_message)
        return 0
    if use_table:
        _print_table(headers, [row_builder(item) for item in items])  # type: ignore[operator]
        return 0
    for item in items:
        print(line_builder(item))  # type: ignore[operator]
    return 0


def _run_stats_report(
    args: argparse.Namespace,
    loader: Callable[[], Sequence[object]],
    exporter: object,
    export_label: str,
    *,
    headers: Sequence[str],
    row_builder: object,
    line_builder: object,
    empty_message: str | None = None,
) -> int:
    try:
        items = loader()
        exported = _maybe_export_stats(args, items, exporter, export_label)
        if exported is not None:
            return exported
    except ValueError as exc:
        print(f"Error: {exc}")
        return 1
    return _render_stats_items(
        items,
        use_table=args.table,
        headers=headers,
        row_builder=row_builder,
        line_builder=line_builder,
        empty_message=empty_message,
    )


def _handle_focus_stats(args: argparse.Namespace, storage: Storage) -> int:
    if sum(bool(flag) for flag in (args.summary, args.by_tag, args.distribution)) > 1:
        print("Error: Cannot combine --summary, --by-tag, and --distribution.")
        return 1
    try:
        if args.distribution:
            return _run_stats_report(
                args,
                lambda: compute_focus_distribution(
                    storage, days=args.days, end_date=args.end_date
                ),
                export_focus_distribution,
                "focus distribution",
                headers=["Tier", "Range", "Sessions", "Share", "Minutes", "Time Share"],
                row_builder=lambda item: [
                    item.bucket,
                    item.label,
                    item.sessions,
                    f"{item.session_pct}%",
                    item.minutes,
                    f"{item.minute_pct}%",
                ],
                line_builder=lambda item: (
                    f"{item.label} ({item.bucket}): {item.sessions} sessions ({item.session_pct}%), "
                    f"{item.minutes}m ({item.minute_pct}%)"
                ),
            )
        if args.summary:
            overview = compute_focus_overview(
                storage, days=args.days, end_date=args.end_date
            )
            exported = _maybe_export_stats(
                args, overview, export_focus_overview, "focus overview"
            )
            if exported is not None:
                return exported
            if args.table:
                _print_table(
                    ["Metric", "Value"],
                    [
                        ["Completed sessions", overview.completed_sessions],
                        ["Stopped sessions", overview.stopped_sessions],
                        ["Total focus (m)", overview.total_minutes],
                        ["Average session (m)", overview.average_minutes],
                        ["Longest session (m)", overview.longest_minutes],
                        ["Task-linked (m)", overview.linked_minutes],
                        ["Unlinked (m)", overview.unlinked_minutes],
                        ["Active focus days", overview.active_days],
                    ],
                )
                return 0
            print("Focus Overview")
            print(
                f"  Sessions: {overview.completed_sessions} completed, "
                f"{overview.stopped_sessions} stopped"
            )
            print(
                f"  Time: {overview.total_minutes}m across {overview.active_days} active days "
                f"(avg {overview.average_minutes}m, longest {overview.longest_minutes}m)"
            )
            print(
                f"  Linkage: {overview.linked_minutes}m task-linked, "
                f"{overview.unlinked_minutes}m unlinked"
            )
            return 0
        if args.by_tag:
            return _run_stats_report(
                args,
                lambda: compute_focus_by_tag(
                    storage, days=args.days, end_date=args.end_date
                ),
                export_tag_focus,
                "tag focus stats",
                headers=["Tag", "Sessions", "Minutes"],
                row_builder=lambda item: [item.tag, item.sessions, item.minutes],
                line_builder=lambda item: f"{item.tag}: {item.minutes}m ({item.sessions} sessions)",
                empty_message="No completed focus sessions found.",
            )
        return _run_stats_report(
            args,
            lambda: compute_focus_by_task(
                storage, days=args.days, end_date=args.end_date
            ),
            export_focus_summary,
            "focus stats",
            headers=["Task", "Title", "Sessions", "Minutes"],
            row_builder=lambda item: [
                f"#{item.task_id}" if item.task_id is not None else "-",
                item.title,
                item.sessions,
                item.minutes,
            ],
            line_builder=lambda item: (
                f"{f'#{item.task_id} ' if item.task_id is not None else ''}"
                f"{item.title}: {item.minutes}m ({item.sessions} sessions)"
            ),
            empty_message="No completed focus sessions found.",
        )
    except ValueError as exc:
        print(f"Error: {exc}")
        return 1


def _handle_stats(args: argparse.Namespace, storage: Storage) -> int:
    if args.stats_action == "daily":
        try:
            stats = compute_daily_stats(storage, target_date=args.date)
        except ValueError as exc:
            print(f"Error: {exc}")
            return 1
        _print_stats_overview(
            f"Daily Stats ({stats.date})",
            stats,
            f"Habit check-ins: {stats.habit_checkins}",
        )
        return 0
    if args.stats_action == "weekly":
        try:
            stats = compute_weekly_stats(storage, end_date=args.end_date)
        except ValueError as exc:
            print(f"Error: {exc}")
            return 1
        _print_stats_overview(
            f"Weekly Stats ({stats.start_date} to {stats.end_date})",
            stats,
            f"Habits: {stats.habit_checkins} check-ins across {stats.active_habits} tracked",
        )
        if args.breakdown:
            _print_stats_days_table(stats.days)
        return 0
    if args.stats_action == "trends":
        try:
            trends = compute_trend_stats(
                storage, days=args.days, end_date=args.end_date
            )
        except ValueError as exc:
            print(f"Error: {exc}")
            return 1
        _print_stats_overview(
            f"Trend Stats ({trends.window_days}d: {trends.start_date} to {trends.end_date})",
            trends,
            f"Habit check-ins: {trends.habit_checkins}",
        )
        if args.table:
            _print_stats_days_table(trends.days)
        return 0
    if args.stats_action == "focus":
        return _handle_focus_stats(args, storage)
    if args.stats_action == "priorities":
        return _run_stats_report(
            args,
            lambda: compute_priority_breakdown(storage, as_of=args.as_of),
            export_priority_breakdown,
            "priority stats",
            headers=["Priority", "Open", "Done", "Overdue", "Total"],
            row_builder=lambda item: [
                item.priority,
                item.open,
                item.done,
                item.overdue,
                item.total,
            ],
            line_builder=lambda item: (
                f"{item.priority}: {item.open} open ({item.overdue} overdue), "
                f"{item.done} done (total: {item.total})"
            ),
        )
    if args.stats_action == "habits":
        return _run_stats_report(
            args,
            lambda: compute_habit_progress(storage, as_of=args.as_of),
            export_habit_progress,
            "habit stats",
            headers=["ID", "Habit", "Week", "Progress", "Bar", "Status", "Streak"],
            row_builder=lambda item: [
                item.habit_id,
                item.name,
                f"{item.weekly_checkins}/{item.target_per_week}",
                f"{item.completion_pct}%",
                render_progress_bar(item.weekly_checkins, item.habit.target_per_week if hasattr(item, "habit") else item.target_per_week, width=10),
                "on-track" if item.on_track else f"{item.remaining} left",
                f"{item.current_streak}d",
            ],
            line_builder=lambda item: (
                f"#{item.habit_id} {item.name}: "
                f"{item.weekly_checkins}/{item.target_per_week} "
                f"({item.completion_pct}%, "
                f"{'on-track' if item.on_track else f'{item.remaining} left'}) "
                f"[streak: {item.current_streak}d]"
            ),
            empty_message="No habits found.",
        )
    if args.stats_action == "tags":
        return _run_stats_report(
            args,
            lambda: compute_tag_breakdown(
                storage, days=args.days, end_date=args.end_date
            ),
            export_tag_breakdown,
            "tag stats",
            headers=["Tag", "Open", "Done", "Notes", "Snippets", "Focus (m)", "Total"],
            row_builder=lambda item: [
                item.tag,
                item.tasks_open,
                item.tasks_done,
                item.notes,
                item.snippets,
                item.focus_minutes,
                item.total_items,
            ],
            line_builder=lambda item: (
                f"{item.tag}: {item.tasks_open} open / {item.tasks_done} done tasks, "
                f"{item.notes} notes, {item.snippets} snippets, {item.focus_minutes}m focus"
            ),
            empty_message="No tagged items found.",
        )
    if args.stats_action == "activity":
        return _run_stats_report(
            args,
            lambda: compute_activity_heatmap(
                storage, days=args.days, end_date=args.end_date
            ),
            export_activity_heatmap,
            "activity heatmap",
            headers=[
                "Date",
                "Events",
                "Level",
                "Tasks",
                "Focus (m)",
                "Notes",
                "Snippets",
                "Habits",
            ],
            row_builder=lambda item: [
                item.date,
                item.total_events,
                f"{item.level}/4",
                item.tasks_completed,
                item.focus_minutes,
                item.notes_created,
                item.snippets_created,
                item.habit_checkins,
            ],
            line_builder=lambda item: (
                f"{item.date}: {item.total_events} events (L{item.level}) - "
                f"{item.focus_minutes}m focus, {item.tasks_completed} tasks, "
                f"{item.habit_checkins} habits"
            ),
        )
    if args.stats_action == "weekdays":
        return _run_stats_report(
            args,
            lambda: compute_weekday_breakdown(
                storage, days=args.days, end_date=args.end_date
            ),
            export_weekday_breakdown,
            "weekday stats",
            headers=[
                "Weekday",
                "Events",
                "Tasks",
                "Focus (m)",
                "Notes",
                "Snippets",
                "Habits",
            ],
            row_builder=lambda item: [
                item.weekday,
                item.total_events,
                item.tasks_completed,
                item.focus_minutes,
                item.notes_created,
                item.snippets_created,
                item.habit_checkins,
            ],
            line_builder=lambda item: (
                f"{item.weekday}: {item.total_events} events - "
                f"{item.focus_minutes}m focus, {item.tasks_completed} tasks, "
                f"{item.habit_checkins} habits"
            ),
        )
    if args.stats_action == "compare":
        try:
            comp = compute_period_comparison(
                storage, days=args.days, end_date=args.end_date
            )
            exported = _maybe_export_stats(
                args, comp, export_period_comparison, "period comparison"
            )
            if exported is not None:
                return exported
        except ValueError as exc:
            print(f"Error: {exc}")
            return 1
        print(
            f"Period Comparison ({comp.window_days}d: "
            f"{comp.current_start}..{comp.current_end} vs "
            f"{comp.previous_start}..{comp.previous_end})"
        )
        if args.table:
            rows = [
                [
                    item.label,
                    item.current,
                    item.previous,
                    _format_signed_delta(item.delta),
                    _format_change_pct(item.change_pct),
                ]
                for item in comp.metrics
            ]
            _print_table(["Metric", "Current", "Previous", "Delta", "Change"], rows)
            return 0
        for item in comp.metrics:
            delta_str = _format_signed_delta(item.delta)
            pct = _format_change_pct(item.change_pct, fallback="")
            pct_str = f", {pct}" if pct else ""
            print(
                f"  {item.label}: {item.current} "
                f"(prev {item.previous}, {delta_str}{pct_str})"
            )
        return 0
    if args.stats_action == "backlog":
        try:
            health = compute_backlog_health(
                storage, stale_days=args.stale_days, as_of=args.as_of
            )
            exported = _maybe_export_stats(
                args, health, export_backlog_health, "backlog health"
            )
            if exported is not None:
                return exported
        except ValueError as exc:
            print(f"Error: {exc}")
            return 1
        avg_lead = _format_optional_days(health.avg_completion_days)
        oldest_desc = (
            f"#{health.oldest_open_task_id} {health.oldest_open_task_title} ({health.oldest_open_days}d)"
            if health.oldest_open_task_id is not None
            else "-"
        )
        if args.table:
            _print_table(
                ["Metric", "Value"],
                [
                    ["As of", health.as_of],
                    ["Open / Done / Total", f"{health.open_tasks} / {health.done_tasks} / {health.total_tasks}"],
                    ["Completion rate", f"{health.completion_rate}%"],
                    ["Overdue", health.overdue_tasks],
                    ["Due today", health.due_today_tasks],
                    ["Due soon (7d)", health.due_soon_tasks],
                    ["No due date", health.no_due_tasks],
                    [f"Stale (>={health.stale_days}d)", health.stale_open_tasks],
                    ["Avg lead time", avg_lead],
                    ["Oldest open", oldest_desc],
                ],
            )
            return 0
        print(f"Backlog Health ({health.as_of})")
        print(
            f"  Tasks: {health.open_tasks} open / {health.done_tasks} done "
            f"(total {health.total_tasks}, {health.completion_rate}%)"
        )
        print(
            f"  Due: {health.overdue_tasks} overdue, {health.due_today_tasks} today, "
            f"{health.due_soon_tasks} soon, {health.no_due_tasks} no due"
        )
        print(
            f"  Stale (>={health.stale_days}d): {health.stale_open_tasks} | "
            f"Avg lead: {avg_lead} | Oldest open: {oldest_desc}"
        )
        return 0
    if args.stats_action == "velocity":
        try:
            report = compute_velocity_stats(
                storage, weeks=args.weeks, end_date=args.end_date
            )
            exported = _maybe_export_stats(
                args, report, export_velocity_report, "velocity stats"
            )
            if exported is not None:
                return exported
        except ValueError as exc:
            print(f"Error: {exc}")
            return 1
        print(
            f"Weekly Velocity ({report.window_weeks}w: {report.start_date}..{report.end_date}) "
            f"- avg {report.avg_tasks_per_week} tasks/wk, "
            f"{report.avg_focus_minutes_per_week}m/wk"
        )
        if args.table:
            rows = [
                [
                    f"{w.week_start}..{w.week_end}",
                    w.tasks_completed,
                    w.focus_minutes,
                    w.focus_sessions,
                    w.notes_created,
                    w.snippets_created,
                    w.habit_checkins,
                    _format_optional_days(w.avg_lead_days),
                ]
                for w in report.weeks
            ]
            _print_table(
                ["Week", "Tasks", "Focus (m)", "Sessions", "Notes", "Snippets", "Habits", "Avg Lead"],
                rows,
            )
            return 0
        for w in report.weeks:
            lead = _format_optional_days(w.avg_lead_days)
            print(
                f"  {w.week_start}..{w.week_end}: {w.tasks_completed} tasks, "
                f"{w.focus_minutes}m focus ({w.focus_sessions} sessions), "
                f"{w.habit_checkins} habits, avg lead {lead}"
            )
        return 0
    if args.stats_action == "vault":
        try:
            vault = compute_vault_stats(
                storage, days=args.days, end_date=args.end_date
            )
            exported = _maybe_export_stats(
                args, vault, export_vault_stats, "vault stats"
            )
            if exported is not None:
                return exported
        except ValueError as exc:
            print(f"Error: {exc}")
            return 1
        if args.table:
            _print_table(
                ["Metric", "Value"],
                [
                    ["Window", f"{vault.start_date}..{vault.end_date} ({vault.window_days}d)"],
                    ["Total items", vault.total_items],
                    ["Notes (total / recent / untagged)", f"{vault.total_notes} / {vault.notes_in_window} / {vault.untagged_notes}"],
                    ["Snippets (total / recent / untagged)", f"{vault.total_snippets} / {vault.snippets_in_window} / {vault.untagged_snippets}"],
                    ["Distinct languages", vault.distinct_languages],
                    ["Distinct tags", vault.distinct_tags],
                ],
            )
            if vault.languages:
                print()
                _print_table(
                    ["Language", "Snippets", "Share"],
                    [[item.language, item.snippets, f"{item.share_pct}%"] for item in vault.languages],
                )
            return 0
        print(
            f"Knowledge Vault ({vault.window_days}d: {vault.start_date}..{vault.end_date})"
        )
        print(
            f"  Totals: {vault.total_items} items "
            f"({vault.total_notes} notes, {vault.total_snippets} snippets)"
        )
        print(
            f"  Recent ({vault.window_days}d): {vault.notes_in_window} notes, "
            f"{vault.snippets_in_window} snippets"
        )
        print(
            f"  Untagged: {vault.untagged_notes} notes, {vault.untagged_snippets} snippets "
            f"| Tags: {vault.distinct_tags} | Languages: {vault.distinct_languages}"
        )
        for lang in vault.languages:
            print(f"  - {lang.language}: {lang.snippets} snippets ({lang.share_pct}%)")
        return 0
    if args.stats_action == "export":
        try:
            if args.period == "daily":
                stats = compute_daily_stats(storage, target_date=args.date)
            elif args.period == "trends":
                stats = compute_trend_stats(
                    storage, days=args.days, end_date=args.date
                )
            else:
                stats = compute_weekly_stats(storage, end_date=args.date)
            output_path = Path(args.output) if args.output else None
            content = export_stats(stats, fmt=args.format, output_path=output_path)
        except ValueError as exc:
            print(f"Error: {exc}")
            return 1
        return _emit_export_result(content, args.format, "stats", output_path)
    return 1


def _handle_export(args: argparse.Namespace, storage: Storage) -> int:
    try:
        output_path = Path(args.output) if args.output else None
        content = export_snapshot(
            storage,
            fmt=args.format,
            entity=args.entity,
            output_path=output_path,
        )
    except ValueError as exc:
        print(f"Error: {exc}")
        return 1
    return _emit_export_result(content, args.format, "backup", output_path)


def _handle_import(args: argparse.Namespace, storage: Storage) -> int:
    try:
        counts = import_snapshot(
            storage,
            Path(args.file),
            entity=args.entity,
            dry_run=args.dry_run,
        )
    except ValueError as exc:
        print(f"Error: {exc}")
        return 1
    if args.json:
        print(json.dumps({**counts, "dry_run": args.dry_run}, indent=2))
        return 0
    prefix = "Dry run: would import" if args.dry_run else "Imported"
    print(
        f"{prefix} {counts['total_imported']} items "
        f"(tasks: {counts['tasks']}, sessions: {counts['sessions']}, "
        f"notes: {counts['notes']}, snippets: {counts['snippets']}, "
        f"habits: {counts['habits']}, habit_logs: {counts['habit_logs']}, "
        f"skipped: {counts['skipped']})."
    )
    return 0


def _handle_serve(args: argparse.Namespace, storage: Storage) -> int:
    if args.port < 0 or args.port > 65535:
        print("Error: Port must be between 0 and 65535.")
        return 1
    try:
        server = create_server(
            storage,
            host=args.host,
            port=args.port,
            quiet=args.quiet,
        )
    except OSError as exc:
        print(f"Error: Unable to start server: {exc}")
        return 1

    url = f"http://{args.host}:{server.server_port}/"
    print(f"DevPulse dashboard listening at {url} (Ctrl+C to stop)")
    if args.open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping DevPulse server.")
    finally:
        server.server_close()
    return 0


def _handle_summary(args: argparse.Namespace, storage: Storage) -> int:
    try:
        summary = build_dashboard_summary(storage, target_date=args.date)
    except ValueError as exc:
        print(f"Error: {exc}")
        return 1
    if args.json:
        print(json.dumps(summary, indent=2))
        return 0
    counts = summary["counts"]
    daily = summary["daily"]
    weekly = summary["weekly"]
    active = summary["active_session"]
    timer_text = (
        f"{active['label']} ({active['duration_minutes']}m)"
        if active is not None
        else "idle"
    )
    print(f"DevPulse Summary ({summary['date']})")
    print(
        f"  Tasks: {counts['tasks_open']} open ({counts['tasks_overdue']} overdue), "
        f"{counts['tasks_done']} done"
    )
    print(
        f"  Focus today: {daily['focus_minutes']}m ({daily['focus_sessions']} sessions) "
        f"| 7d: {weekly['focus_minutes']}m"
    )
    print(f"  Active timer: {timer_text}")
    print(
        f"  Habits: {counts['habits']} tracked, top streak {summary['top_streak']}d, "
        f"{daily['habit_checkins']} check-ins today"
    )
    print(f"  Active streak: {summary['active_day_streak']}d")
    print(f"  Vault: {counts['notes']} notes, {counts['snippets']} snippets")
    return 0


def _handle_standup(args: argparse.Namespace, storage: Storage) -> int:
    try:
        report = build_standup_report(storage, target_date=args.date)
        output_path = Path(args.output) if args.output else None
        content = export_standup_report(
            report, fmt=args.format, output_path=output_path
        )
    except ValueError as exc:
        print(f"Error: {exc}")
        return 1
    return _emit_export_result(content, args.format, "standup", output_path)


def _handle_tags(args: argparse.Namespace, storage: Storage) -> int:
    if args.rename is not None and args.remove is not None:
        print("Error: Cannot use --rename and --remove together.")
        return 1
    if args.rename is not None:
        old_tag, new_tag = args.rename
        try:
            counts = storage.rename_tag(old_tag, new_tag)
        except ValueError as exc:
            print(f"Error: {exc}")
            return 1
        print(
            f"Renamed tag '{old_tag.strip().lower()}' -> '{new_tag.strip().lower()}' "
            f"across {counts['total']} items "
            f"(tasks: {counts['tasks']}, notes: {counts['notes']}, snippets: {counts['snippets']})."
        )
        return 0
    if args.remove is not None:
        try:
            counts = storage.remove_tag(args.remove)
        except ValueError as exc:
            print(f"Error: {exc}")
            return 1
        print(
            f"Removed tag '{args.remove.strip().lower()}' across {counts['total']} items "
            f"(tasks: {counts['tasks']}, notes: {counts['notes']}, snippets: {counts['snippets']})."
        )
        return 0
    return _print_count_list(
        storage.count_tags(entity=args.entity),
        ("Tag", "Count"),
        use_table=args.table,
        empty_message="No tags found.",
    )


def _handle_search(args: argparse.Namespace, storage: Storage) -> int:
    try:
        results = storage.search_workspace(args.query, entity=args.entity)
    except ValueError as exc:
        print(f"Error: {exc}")
        return 1

    if args.json:
        payload = {
            "query": args.query.strip(),
            "entity": args.entity,
            "tasks": [asdict(t) for t in results["tasks"]],
            "notes": [asdict(n) for n in results["notes"]],
            "snippets": [asdict(s) for s in results["snippets"]],
            "habits": [asdict(h) for h in results["habits"]],
        }
        print(json.dumps(payload, indent=2))
        return 0

    rows: list[list[object]] = []
    for task in results["tasks"]:
        rows.append(["task", task.id, task.title, f"{task.status} ({task.priority})"])
    for note in results["notes"]:
        rows.append(["note", note.id, note.title, ", ".join(note.tags) or "-"])
    for snippet in results["snippets"]:
        rows.append(["snippet", snippet.id, snippet.title, snippet.language])
    for habit in results["habits"]:
        rows.append(["habit", habit.id, habit.name, f"{habit.target_per_week}/week"])

    if not rows:
        print("No matching items found.")
        return 0
    if args.table:
        _print_table(["Type", "ID", "Title", "Details"], rows)
        return 0
    for kind, item_id, title, details in rows:
        print(f"[{kind}] #{item_id} {title} ({details})")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point."""
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "completion":
        print(generate_completion(parser, args.shell), end="")
        return 0
    config = Config.from_env()
    storage = Storage(config.db_path)

    handlers = {
        "task": _handle_task,
        "timer": _handle_timer,
        "note": _handle_note,
        "snippet": _handle_snippet,
        "habit": _handle_habit,
        "stats": _handle_stats,
        "export": _handle_export,
        "import": _handle_import,
        "serve": _handle_serve,
        "summary": _handle_summary,
        "standup": _handle_standup,
        "tags": _handle_tags,
        "search": _handle_search,
    }
    handler = handlers.get(args.command)
    return handler(args, storage) if handler is not None else 1
