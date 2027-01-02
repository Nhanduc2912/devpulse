"""Unit tests for DevPulse CLI commands."""

from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import MagicMock, patch

from devpulse.cli import main


class CliTaskTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.prev_env = os.environ.get("DEVPULSE_DATA_DIR")
        os.environ["DEVPULSE_DATA_DIR"] = str(Path(self.tmp_dir.name))

    def tearDown(self) -> None:
        if self.prev_env is None:
            os.environ.pop("DEVPULSE_DATA_DIR", None)
        else:
            os.environ["DEVPULSE_DATA_DIR"] = self.prev_env
        self.tmp_dir.cleanup()

    def _run_cli(self, *args: str) -> tuple[int, str]:
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = main(list(args))
        return code, buf.getvalue()

    def test_task_lifecycle(self) -> None:
        code, out = self._run_cli("task", "add", "Build CLI", "--priority", "high")
        self.assertEqual(code, 0)
        self.assertIn("Added (high): Build CLI", out)

        code, out = self._run_cli("task", "list")
        self.assertEqual(code, 0)
        self.assertIn("#1 (high) Build CLI", out)

        code, out = self._run_cli("task", "done", "1")
        self.assertEqual(code, 0)
        self.assertIn("Completed task #1", out)

        code, out = self._run_cli("task", "show", "1")
        self.assertEqual(code, 0)
        self.assertIn("# Task #1: Build CLI", out)
        self.assertIn("Status: done | Priority: high", out)
        self.assertIn("Focus: 0 completed sessions (0m)", out)

        code, out = self._run_cli("task", "show", "999")
        self.assertEqual(code, 1)
        self.assertIn("not found", out)

        code, out = self._run_cli("task", "reopen", "1")
        self.assertEqual(code, 0)
        self.assertIn("Reopened task #1", out)

        code, out = self._run_cli("task", "reopen", "1")
        self.assertEqual(code, 1)
        self.assertIn("not found or not completed", out)

        code, out = self._run_cli("task", "rm", "1")
        self.assertEqual(code, 0)
        self.assertIn("Deleted task #1", out)

    def test_task_overdue_filter(self) -> None:
        self._run_cli("task", "add", "Past due item", "--due", "2020-01-01")
        self._run_cli("task", "add", "Future item", "--due", "2099-01-01")

        code, out = self._run_cli("task", "list", "--overdue")
        self.assertEqual(code, 0)
        self.assertIn("Past due item", out)
        self.assertNotIn("Future item", out)

    def test_task_due_soon_and_clear_done(self) -> None:
        from datetime import datetime, timedelta, timezone

        today = datetime.now(timezone.utc).date()
        in_two_days = (today + timedelta(days=2)).isoformat()
        in_twenty_days = (today + timedelta(days=20)).isoformat()

        self._run_cli("task", "add", "Soon task", "--due", in_two_days)
        self._run_cli("task", "add", "Later task", "--due", in_twenty_days)
        self._run_cli("task", "add", "Completed task")
        self._run_cli("task", "done", "3")

        code, out = self._run_cli("task", "list", "--due-soon")
        self.assertEqual(code, 0)
        self.assertIn("Soon task", out)
        self.assertNotIn("Later task", out)

        code, err_out = self._run_cli("task", "list", "--overdue", "--due-soon")
        self.assertEqual(code, 1)
        self.assertIn("Error:", err_out)

        code, neg_out = self._run_cli("task", "list", "--due-soon", "-1")
        self.assertEqual(code, 1)
        self.assertIn("Error:", neg_out)

        code, cleared_out = self._run_cli("task", "clear-done")
        self.assertEqual(code, 0)
        self.assertIn("Cleared 1 completed task.", cleared_out)

        code, empty_clear = self._run_cli("task", "clear-done")
        self.assertEqual(code, 0)
        self.assertIn("No completed tasks to clear.", empty_clear)

    def test_task_edit_command(self) -> None:
        self._run_cli(
            "task",
            "add",
            "Draft task",
            "--priority",
            "low",
            "--tags",
            "old",
            "--due",
            "2026-12-25",
        )
        code, out = self._run_cli(
            "task",
            "edit",
            "1",
            "--title",
            "Final task",
            "--priority",
            "high",
            "--tags",
            "new,api",
            "--clear-due",
        )
        self.assertEqual(code, 0)
        self.assertIn("[1] Updated (high): Final task [new, api]", out)
        self.assertNotIn("due:", out)

        code, out = self._run_cli("task", "edit", "1")
        self.assertEqual(code, 1)
        self.assertIn("Error:", out)

        code, out = self._run_cli("task", "edit", "99", "--title", "Missing")
        self.assertEqual(code, 1)
        self.assertIn("not found", out)

    def test_task_tags_due_search_and_sort(self) -> None:
        code, out = self._run_cli(
            "task",
            "add",
            "Fix auth bug",
            "--priority",
            "high",
            "--tags",
            "auth,backend",
            "--due",
            "2026-12-25",
        )
        self.assertEqual(code, 0)
        self.assertIn("[auth, backend]", out)
        self.assertIn("(due: 2026-12-25)", out)

        self._run_cli("task", "add", "Refactor CSS", "--priority", "low", "--tags", "ui")

        code, out = self._run_cli("task", "list", "--tag", "auth")
        self.assertEqual(code, 0)
        self.assertIn("Fix auth bug", out)
        self.assertNotIn("Refactor CSS", out)

        code, out = self._run_cli("task", "list", "--search", "refactor")
        self.assertEqual(code, 0)
        self.assertIn("Refactor CSS", out)
        self.assertNotIn("Fix auth bug", out)

        code, out = self._run_cli("task", "list", "--sort", "priority")
        self.assertEqual(code, 0)
        lines = [line for line in out.strip().splitlines() if line]
        self.assertIn("Fix auth bug", lines[0])
        self.assertIn("Refactor CSS", lines[1])

        code, out = self._run_cli("task", "list", "--priority", "high")
        self.assertEqual(code, 0)
        self.assertIn("Fix auth bug", out)
        self.assertNotIn("Refactor CSS", out)

        self._run_cli("task", "add", "Untagged chore")
        code, untagged_out = self._run_cli("task", "list", "--untagged")
        self.assertEqual(code, 0)
        self.assertIn("Untagged chore", untagged_out)
        self.assertNotIn("Fix auth bug", untagged_out)

        code, bad_tag_combo = self._run_cli(
            "task", "list", "--tag", "auth", "--untagged"
        )
        self.assertEqual(code, 1)
        self.assertIn("Error:", bad_tag_combo)

        code, dated_tasks = self._run_cli(
            "task", "list", "--since", "2020-01-01", "--until", "2099-12-31"
        )
        self.assertEqual(code, 0)
        self.assertIn("Untagged chore", dated_tasks)

        code, bad_task_dates = self._run_cli(
            "task", "list", "--since", "2026-12-20", "--until", "2026-12-10"
        )
        self.assertEqual(code, 1)
        self.assertIn("Error:", bad_task_dates)

    def test_task_add_invalid_due_returns_error(self) -> None:
        code, out = self._run_cli("task", "add", "Bad task", "--due", "invalid-date")
        self.assertEqual(code, 1)
        self.assertIn("Error:", out)

    def test_timer_cli_workflow(self) -> None:
        code, out = self._run_cli("timer", "status")
        self.assertEqual(code, 0)
        self.assertIn("No active focus session", out)

        code, out = self._run_cli("timer", "start", "API refactor", "--minutes", "25")
        self.assertEqual(code, 0)
        self.assertIn("Started focus session #1: API refactor (25m)", out)

        code, out = self._run_cli("timer", "status")
        self.assertEqual(code, 0)
        self.assertIn("Active session #1: API refactor", out)

        code, out = self._run_cli("timer", "stop", "--completed")
        self.assertEqual(code, 0)
        self.assertIn("Stopped session #1 (completed)", out)

        code, out = self._run_cli("timer", "log", "Docs polish", "--minutes", "15")
        self.assertEqual(code, 0)
        self.assertIn("Logged session #2: Docs polish (15m)", out)

        code, out = self._run_cli("timer", "list")
        self.assertEqual(code, 0)
        self.assertIn("Docs polish", out)
        self.assertIn("API refactor", out)

        code, out = self._run_cli("timer", "list", "--status", "completed", "--table")
        self.assertEqual(code, 0)
        self.assertIn("Status", out)
        self.assertIn("Docs polish", out)

        code, bad_range = self._run_cli("timer", "list", "--since", "2026-12-20", "--until", "2026-12-10")
        self.assertEqual(code, 1)
        self.assertIn("Error:", bad_range)

        self._run_cli("task", "add", "Linked task")
        code, out = self._run_cli(
            "timer", "edit", "2", "--label", "Docs review", "--minutes", "30", "--task-id", "1"
        )
        self.assertEqual(code, 0)
        self.assertIn("Updated session #2: Docs review (30m) [task #1]", out)

        code, out = self._run_cli("timer", "edit", "2", "--clear-task")
        self.assertEqual(code, 0)
        self.assertNotIn("[task #1]", out)

        code, out = self._run_cli("timer", "edit", "2")
        self.assertEqual(code, 1)
        self.assertIn("Error:", out)

        code, out = self._run_cli("timer", "rm", "2")
        self.assertEqual(code, 0)
        self.assertIn("Deleted focus session #2", out)

        code, out = self._run_cli("timer", "rm", "999")
        self.assertEqual(code, 1)
        self.assertIn("not found", out)

        code, dated_log = self._run_cli(
            "timer", "log", "Retro sprint", "--minutes", "20", "--date", "2026-12-10"
        )
        self.assertEqual(code, 0)
        self.assertIn("Logged session #3: Retro sprint (20m)", dated_log)

        code, search_out = self._run_cli("timer", "list", "--search", "retro")
        self.assertEqual(code, 0)
        self.assertIn("Retro sprint", search_out)

        code, show_out = self._run_cli("timer", "show", "3")
        self.assertEqual(code, 0)
        self.assertIn("# Focus Session #3: Retro sprint", show_out)
        self.assertIn("Duration: 20m", show_out)

        code, show_missing = self._run_cli("timer", "show", "999")
        self.assertEqual(code, 1)
        self.assertIn("not found", show_missing)

        code, bad_dated_log = self._run_cli(
            "timer", "log", "Bad", "--minutes", "20", "--date", "not-a-date"
        )
        self.assertEqual(code, 1)
        self.assertIn("Error:", bad_dated_log)

        self._run_cli("timer", "start", "Stopped sprint", "--minutes", "10")
        self._run_cli("timer", "stop")
        code, cleared = self._run_cli("timer", "clear-stopped")
        self.assertEqual(code, 0)
        self.assertIn("Cleared 1 stopped focus session.", cleared)

        code, cleared_empty = self._run_cli("timer", "clear-stopped")
        self.assertEqual(code, 0)
        self.assertIn("No stopped focus sessions to clear.", cleared_empty)

    def test_note_cli_workflow(self) -> None:
        code, out = self._run_cli(
            "note",
            "add",
            "Daily log",
            "--body",
            "Implemented SQLite note persistence.",
            "--tags",
            "journal,sqlite",
        )
        self.assertEqual(code, 0)
        self.assertIn("Saved note: Daily log [journal, sqlite]", out)

        code, out = self._run_cli("note", "list")
        self.assertEqual(code, 0)
        self.assertIn("#1 Daily log", out)

        code, out = self._run_cli("note", "list", "--table")
        self.assertEqual(code, 0)
        self.assertIn("ID | Title", out)

        code, out = self._run_cli("note", "list", "--search", "persistence")
        self.assertEqual(code, 0)
        self.assertIn("Daily log", out)

        self._run_cli("note", "add", "Plain memo", "--body", "No tags")
        code, untagged_notes = self._run_cli("note", "list", "--untagged")
        self.assertEqual(code, 0)
        self.assertIn("Plain memo", untagged_notes)
        self.assertNotIn("Daily log", untagged_notes)

        code, bad_note_combo = self._run_cli(
            "note", "list", "--tag", "journal", "--untagged"
        )
        self.assertEqual(code, 1)
        self.assertIn("Error:", bad_note_combo)

        code, out = self._run_cli("note", "search", "persistence")
        self.assertEqual(code, 0)
        self.assertIn("Daily log", out)

        code, out = self._run_cli("note", "show", "1")
        self.assertEqual(code, 0)
        self.assertIn("# Daily log (#1)", out)
        self.assertIn("Implemented SQLite note persistence.", out)

        code, out = self._run_cli(
            "note",
            "edit",
            "1",
            "--title",
            "Updated log",
            "--body",
            "Added edit support.",
            "--tags",
            "journal,updated",
        )
        self.assertEqual(code, 0)
        self.assertIn("[1] Updated note: Updated log [journal, updated]", out)

        code, out = self._run_cli("note", "edit", "1")
        self.assertEqual(code, 1)
        self.assertIn("Error:", out)

        code, out = self._run_cli("note", "rm", "1")
        self.assertEqual(code, 0)
        self.assertIn("Deleted note #1.", out)

        code, out = self._run_cli("note", "show", "1")
        self.assertEqual(code, 1)
        self.assertIn("not found", out)

    def test_snippet_cli_workflow(self) -> None:
        code, out = self._run_cli(
            "snippet",
            "add",
            "Read JSON",
            "--lang",
            "Python",
            "--code",
            "json.loads(text)",
            "--tags",
            "json,std",
        )
        self.assertEqual(code, 0)
        self.assertIn("Saved snippet (python): Read JSON [json, std]", out)

        code, out = self._run_cli("snippet", "list", "--lang", "python")
        self.assertEqual(code, 0)
        self.assertIn("#1 (python) Read JSON", out)

        code, out = self._run_cli("snippet", "list", "--lang", "python", "--table")
        self.assertEqual(code, 0)
        self.assertIn("ID | Language | Title", out)

        code, out = self._run_cli("snippet", "get", "1")
        self.assertEqual(code, 0)
        self.assertIn("json.loads(text)", out)

        code, raw_out = self._run_cli("snippet", "get", "1", "--raw")
        self.assertEqual(code, 0)
        self.assertEqual(raw_out.strip(), "json.loads(text)")

        self._run_cli("snippet", "add", "Plain bash", "--lang", "bash", "--code", "pwd")
        code, untagged_snips = self._run_cli("snippet", "list", "--untagged")
        self.assertEqual(code, 0)
        self.assertIn("Plain bash", untagged_snips)
        self.assertNotIn("Read JSON", untagged_snips)

        code, out = self._run_cli("snippet", "langs", "--table")
        self.assertEqual(code, 0)
        self.assertIn("Language | Count", out)

        code, out = self._run_cli(
            "snippet",
            "edit",
            "1",
            "--title",
            "Parse JSON",
            "--code",
            "json.loads(raw)",
        )
        self.assertEqual(code, 0)
        self.assertIn("[1] Updated snippet (python): Parse JSON", out)

        code, out = self._run_cli("snippet", "edit", "1")
        self.assertEqual(code, 1)
        self.assertIn("Error:", out)

        code, out = self._run_cli("snippet", "rm", "1")
        self.assertEqual(code, 0)
        self.assertIn("Deleted snippet #1.", out)

        code, out = self._run_cli("snippet", "get", "1")
        self.assertEqual(code, 1)
        self.assertIn("not found", out)

    def test_cli_error_paths(self) -> None:
        code, out = self._run_cli("timer", "stop")
        self.assertEqual(code, 1)
        self.assertIn("No active focus session", out)

        code, out = self._run_cli("note", "add", "   ")
        self.assertEqual(code, 1)
        self.assertIn("Error:", out)

        code, out = self._run_cli("snippet", "add", "Empty", "--lang", "py", "--code", " ")
        self.assertEqual(code, 1)
        self.assertIn("Error:", out)

        code, out = self._run_cli("habit", "check", "999")
        self.assertEqual(code, 1)
        self.assertIn("Error:", out)

    def test_habit_cli_workflow(self) -> None:
        code, out = self._run_cli("habit", "add", "Daily coding", "--target", "6")
        self.assertEqual(code, 0)
        self.assertIn("Added habit: Daily coding (target: 6/week)", out)

        code, out = self._run_cli("habit", "list")
        self.assertEqual(code, 0)
        self.assertIn("#1 Daily coding (target: 6/week)", out)

        code, out = self._run_cli("habit", "list", "--table")
        self.assertEqual(code, 0)
        self.assertIn("ID | Habit", out)

        code, out = self._run_cli("habit", "check", "1", "--date", "2026-12-17")
        self.assertEqual(code, 0)
        self.assertIn("Checked in habit #1 for 2026-12-17", out)

        code, out = self._run_cli("habit", "check", "1", "--date", "2026-12-18")
        self.assertEqual(code, 0)
        self.assertIn("Checked in habit #1 for 2026-12-18", out)

        code, out = self._run_cli("habit", "check", "1", "--date", "2026-12-18")
        self.assertEqual(code, 0)
        self.assertIn("Already checked in habit #1 for 2026-12-18", out)

        code, out = self._run_cli("habit", "streak", "1", "--as-of", "2026-12-18")
        self.assertEqual(code, 0)
        self.assertIn("current 2d, longest 2d, total 2 (today: yes)", out)
        self.assertIn("[week: 2/6]", out)

        code, out = self._run_cli(
            "habit", "streak", "--as-of", "2026-12-18", "--table"
        )
        self.assertEqual(code, 0)
        self.assertIn("Week", out)
        self.assertIn("2/6", out)

        code, out = self._run_cli("habit", "uncheck", "1", "--date", "2026-12-18")
        self.assertEqual(code, 0)
        self.assertIn("Removed check-in for habit #1 on 2026-12-18", out)

        code, out = self._run_cli("habit", "uncheck", "1", "--date", "2026-12-18")
        self.assertEqual(code, 0)
        self.assertIn("No check-in found for habit #1 on 2026-12-18", out)

        code, out = self._run_cli("habit", "edit", "1", "--name", "Code daily", "--target", "5")
        self.assertEqual(code, 0)
        self.assertIn("[1] Updated habit: Code daily (target: 5/week)", out)

        code, out = self._run_cli("habit", "edit", "1")
        self.assertEqual(code, 1)
        self.assertIn("Error:", out)

        code, out = self._run_cli("habit", "edit", "999", "--name", "Ghost")
        self.assertEqual(code, 1)
        self.assertIn("not found", out)

        code, logs_out = self._run_cli("habit", "logs", "1", "--limit", "1", "--table")
        self.assertEqual(code, 0)
        self.assertIn("Date", logs_out)
        self.assertIn("2026-12-17", logs_out)

        code, ranged_logs = self._run_cli(
            "habit", "logs", "1", "--since", "2026-12-17", "--until", "2026-12-17"
        )
        self.assertEqual(code, 0)
        self.assertIn("2026-12-17", ranged_logs)

        code, bad_logs_range = self._run_cli("habit", "logs", "1", "--since", "bad")
        self.assertEqual(code, 1)
        self.assertIn("Error:", bad_logs_range)

        code, missing_logs = self._run_cli("habit", "logs", "999")
        self.assertEqual(code, 1)
        self.assertIn("not found", missing_logs)

        code, out = self._run_cli("habit", "rm", "1")
        self.assertEqual(code, 0)
        self.assertIn("Deleted habit #1.", out)

    def test_stats_cli_workflow(self) -> None:
        self._run_cli("task", "add", "Prepare release")
        self._run_cli("task", "done", "1")
        self._run_cli("timer", "log", "Focus sprint", "--minutes", "25")
        self._run_cli("note", "add", "Standup", "--body", "Completed sprint")
        self._run_cli("habit", "add", "Daily coding")
        self._run_cli("habit", "check", "1")

        code, out = self._run_cli("stats", "daily")
        self.assertEqual(code, 0)
        self.assertIn("Daily Stats", out)
        self.assertIn("Tasks: 1 completed / 1 created", out)
        self.assertIn("Focus: 1 sessions (25m)", out)
        self.assertIn("Habit check-ins: 1", out)

        code, out = self._run_cli("stats", "weekly")
        self.assertEqual(code, 0)
        self.assertIn("Weekly Stats", out)
        self.assertIn("Habits: 1 check-ins across 1 tracked", out)

        code, out = self._run_cli("stats", "daily", "--date", "invalid")
        self.assertEqual(code, 1)
        self.assertIn("Error:", out)

        code, out = self._run_cli("stats", "trends", "--days", "5", "--table")
        self.assertEqual(code, 0)
        self.assertIn("Trend Stats (5d:", out)
        self.assertIn("Focus (m)", out)

        code, out = self._run_cli("stats", "trends", "--days", "0")
        self.assertEqual(code, 1)
        self.assertIn("Error:", out)

        code, out = self._run_cli(
            "stats", "export", "--period", "trends", "--days", "5", "--format", "md"
        )
        self.assertEqual(code, 0)
        self.assertIn("# Trend Stats (5 days:", out)

        self._run_cli("timer", "log", "Linked focus", "--minutes", "20", "--task-id", "1")
        code, out = self._run_cli("stats", "focus")
        self.assertEqual(code, 0)
        self.assertIn("#1 Prepare release: 20m (1 sessions)", out)
        self.assertIn("Unlinked focus: 25m (1 sessions)", out)

        code, out = self._run_cli("stats", "focus", "--table")
        self.assertEqual(code, 0)
        self.assertIn("Task", out)
        self.assertIn("Minutes", out)

        code, out = self._run_cli("stats", "focus", "--format", "csv")
        self.assertEqual(code, 0)
        self.assertIn("task_id,title,sessions,minutes", out)

        code, out = self._run_cli("stats", "focus", "--days", "0")
        self.assertEqual(code, 1)
        self.assertIn("Error:", out)

        code, focus_summary = self._run_cli("stats", "focus", "--summary")
        self.assertEqual(code, 0)
        self.assertIn("Focus Overview", focus_summary)
        self.assertIn("45m", focus_summary)

        code, focus_summary_tbl = self._run_cli("stats", "focus", "--summary", "--table")
        self.assertEqual(code, 0)
        self.assertIn("Completed sessions", focus_summary_tbl)

        code, focus_summary_md = self._run_cli("stats", "focus", "--summary", "--format", "md")
        self.assertEqual(code, 0)
        self.assertIn("# Focus Session Overview", focus_summary_md)

        code, conflict_focus = self._run_cli("stats", "focus", "--summary", "--by-tag")
        self.assertEqual(code, 1)
        self.assertIn("Error:", conflict_focus)

        self._run_cli("task", "add", "Overdue high", "--priority", "high", "--due", "2020-01-01")
        code, out = self._run_cli("stats", "priorities", "--as-of", "2026-12-18")
        self.assertEqual(code, 0)
        self.assertIn("high: 1 open (1 overdue), 0 done (total: 1)", out)

        code, out = self._run_cli("stats", "priorities", "--table")
        self.assertEqual(code, 0)
        self.assertIn("Priority | Open | Done | Overdue | Total", out)

        code, out = self._run_cli("stats", "priorities", "--as-of", "invalid")
        self.assertEqual(code, 1)
        self.assertIn("Error:", out)

        code, prio_csv = self._run_cli("stats", "priorities", "--format", "csv")
        self.assertEqual(code, 0)
        self.assertIn("priority,open,done,overdue,total", prio_csv)

        code, habits_out = self._run_cli("stats", "habits")
        self.assertEqual(code, 0)
        self.assertIn("Daily coding: 1/7", habits_out)

        code, habits_table = self._run_cli("stats", "habits", "--table")
        self.assertEqual(code, 0)
        self.assertIn("ID | Habit", habits_table)
        self.assertIn("Progress", habits_table)
        self.assertIn("Bar", habits_table)
        self.assertIn("[#---------]", habits_table)

        code, bad_habits = self._run_cli("stats", "habits", "--as-of", "invalid")
        self.assertEqual(code, 1)
        self.assertIn("Error:", bad_habits)

        code, habits_csv = self._run_cli("stats", "habits", "--format", "csv")
        self.assertEqual(code, 0)
        self.assertIn("habit_id,name,weekly_checkins", habits_csv)

        self._run_cli("task", "add", "Tag focus task", "--tags", "api")
        self._run_cli("timer", "log", "Tag sprint", "--minutes", "30", "--task-id", "3")
        code, tag_focus_out = self._run_cli("stats", "focus", "--by-tag", "--table")
        self.assertEqual(code, 0)
        self.assertIn("Tag", tag_focus_out)
        self.assertIn("Sessions", tag_focus_out)
        self.assertIn("Minutes", tag_focus_out)
        self.assertIn("api", tag_focus_out)

        code, tag_focus_csv = self._run_cli("stats", "focus", "--by-tag", "--format", "csv")
        self.assertEqual(code, 0)
        self.assertIn("tag,sessions,minutes", tag_focus_csv)

        code, tag_stats_table = self._run_cli("stats", "tags", "--table")
        self.assertEqual(code, 0)
        self.assertIn("Tag", tag_stats_table)
        self.assertIn("Focus (m)", tag_stats_table)
        self.assertIn("api", tag_stats_table)

        code, tag_stats_csv = self._run_cli("stats", "tags", "--format", "csv")
        self.assertEqual(code, 0)
        self.assertIn("tag,tasks_open,tasks_done", tag_stats_csv)

        code, bad_tag_stats = self._run_cli("stats", "tags", "--days", "0")
        self.assertEqual(code, 1)
        self.assertIn("Error:", bad_tag_stats)

        code, activity_out = self._run_cli("stats", "activity", "--days", "5")
        self.assertEqual(code, 0)
        self.assertIn("events (L", activity_out)

        code, activity_table = self._run_cli("stats", "activity", "--days", "3", "--table")
        self.assertEqual(code, 0)
        self.assertIn("Date", activity_table)
        self.assertIn("Events | Level", activity_table)

        code, activity_csv = self._run_cli("stats", "activity", "--days", "3", "--format", "csv")
        self.assertEqual(code, 0)
        self.assertIn("date,tasks_completed,focus_sessions", activity_csv)

        code, bad_activity = self._run_cli("stats", "activity", "--days", "0")
        self.assertEqual(code, 1)
        self.assertIn("Error:", bad_activity)

        code, weekday_out = self._run_cli("stats", "weekdays", "--days", "7")
        self.assertEqual(code, 0)
        self.assertIn("Monday:", weekday_out)

        code, weekday_tbl = self._run_cli("stats", "weekdays", "--days", "7", "--table")
        self.assertEqual(code, 0)
        self.assertIn("Weekday", weekday_tbl)
        self.assertIn("Events | Tasks", weekday_tbl)
        self.assertIn("Wednesday", weekday_tbl)

        code, weekday_csv = self._run_cli("stats", "weekdays", "--format", "csv")
        self.assertEqual(code, 0)
        self.assertIn("weekday,tasks_completed", weekday_csv)

        code, bad_weekday = self._run_cli("stats", "weekdays", "--days", "0")
        self.assertEqual(code, 1)
        self.assertIn("Error:", bad_weekday)

        code, compare_out = self._run_cli("stats", "compare", "--days", "7")
        self.assertEqual(code, 0)
        self.assertIn("Period Comparison (7d:", compare_out)
        self.assertIn("Tasks completed:", compare_out)

        code, compare_tbl = self._run_cli("stats", "compare", "--days", "7", "--table")
        self.assertEqual(code, 0)
        self.assertIn("Metric", compare_tbl)
        self.assertIn("Delta", compare_tbl)

        code, compare_csv = self._run_cli("stats", "compare", "--format", "csv")
        self.assertEqual(code, 0)
        self.assertIn("metric,label,current,previous,delta,change_pct", compare_csv)

        code, bad_compare = self._run_cli("stats", "compare", "--days", "0")
        self.assertEqual(code, 1)
        self.assertIn("Error:", bad_compare)

    def test_export_cli_workflow(self) -> None:
        self._run_cli("task", "add", "Exportable task", "--priority", "high")
        self._run_cli("habit", "add", "Daily review")

        code, out = self._run_cli("export", "--format", "json", "--entity", "tasks")
        self.assertEqual(code, 0)
        self.assertIn('"title": "Exportable task"', out)

        backup_path = Path(self.tmp_dir.name) / "backup.md"
        code, out = self._run_cli(
            "export", "--format", "md", "--output", str(backup_path)
        )
        self.assertEqual(code, 0)
        self.assertIn("Exported md backup to", out)
        self.assertTrue(backup_path.exists())
        self.assertIn("# DevPulse Export", backup_path.read_text(encoding="utf-8"))

        code, out = self._run_cli("stats", "export", "--period", "daily", "--format", "csv")
        self.assertEqual(code, 0)
        self.assertIn("tasks_created,tasks_completed", out)

        code, out = self._run_cli("task", "list", "--table")
        self.assertEqual(code, 0)
        self.assertIn("ID | Status | Priority", out)

        code, out = self._run_cli("habit", "streak", "--table")
        self.assertEqual(code, 0)
        self.assertIn("ID | Habit", out)

        code, out = self._run_cli("stats", "weekly", "--breakdown")
        self.assertEqual(code, 0)
        self.assertIn("Date", out)
        self.assertIn("Tasks Done", out)

    def test_import_cli_and_vault_date_filters(self) -> None:
        self._run_cli("task", "add", "Backup task", "--priority", "high")
        self._run_cli("timer", "log", "Backup sprint", "--minutes", "30", "--task-id", "1")
        self._run_cli("note", "add", "Backup note", "--body", "Keep safe")
        self._run_cli("snippet", "add", "Echo", "--lang", "bash", "--code", "echo ok")

        backup_json = Path(self.tmp_dir.name) / "snapshot.json"
        code, _ = self._run_cli("export", "--format", "json", "--output", str(backup_json))
        self.assertEqual(code, 0)

        # Fresh data dir for restore
        with tempfile.TemporaryDirectory() as restore_dir:
            prev = os.environ["DEVPULSE_DATA_DIR"]
            os.environ["DEVPULSE_DATA_DIR"] = restore_dir
            try:
                code, dry_out = self._run_cli("import", str(backup_json), "--dry-run", "--json")
                self.assertEqual(code, 0)
                dry_payload = json.loads(dry_out)
                self.assertTrue(dry_payload["dry_run"])
                self.assertEqual(dry_payload["total_imported"], 4)

                code, imp_out = self._run_cli("import", str(backup_json))
                self.assertEqual(code, 0)
                self.assertIn("Imported 4 items", imp_out)

                code, bad_note_range = self._run_cli("note", "list", "--since", "bad-date")
                self.assertEqual(code, 1)
                self.assertIn("Error:", bad_note_range)

                code, bad_snip_range = self._run_cli(
                    "snippet", "list", "--since", "2026-12-20", "--until", "2026-12-10"
                )
                self.assertEqual(code, 1)
                self.assertIn("Error:", bad_snip_range)

                code, note_filtered = self._run_cli("note", "list", "--since", "2020-01-01")
                self.assertEqual(code, 0)
                self.assertIn("Backup note", note_filtered)

                code, snip_filtered = self._run_cli("snippet", "list", "--since", "2020-01-01")
                self.assertEqual(code, 0)
                self.assertIn("Echo", snip_filtered)
            finally:
                os.environ["DEVPULSE_DATA_DIR"] = prev

        code, missing_import = self._run_cli("import", str(Path(self.tmp_dir.name) / "missing.json"))
        self.assertEqual(code, 1)
        self.assertIn("Error:", missing_import)

    def test_completion_cli_command(self) -> None:
        code, out = self._run_cli("completion", "bash")
        self.assertEqual(code, 0)
        self.assertIn("_devpulse_completions", out)

        code, out = self._run_cli("completion", "powershell")
        self.assertEqual(code, 0)
        self.assertIn("Register-ArgumentCompleter", out)

    def test_serve_cli_command(self) -> None:
        code, out = self._run_cli("serve", "--port", "70000")
        self.assertEqual(code, 1)
        self.assertIn("Port must be between 0 and 65535", out)

        fake_server = MagicMock()
        fake_server.server_port = 8420
        fake_server.serve_forever.side_effect = KeyboardInterrupt
        with patch("devpulse.cli.create_server", return_value=fake_server) as mock_create:
            with patch("devpulse.cli.webbrowser.open") as mock_open:
                code, out = self._run_cli(
                    "serve", "--host", "127.0.0.1", "--port", "8420", "--open", "--quiet"
                )
        self.assertEqual(code, 0)
        self.assertIn("http://127.0.0.1:8420/", out)
        mock_create.assert_called_once()
        mock_open.assert_called_once_with("http://127.0.0.1:8420/")
        fake_server.serve_forever.assert_called_once()
        fake_server.server_close.assert_called_once()

    def test_cli_version_flag(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            with self.assertRaises(SystemExit) as ctx:
                main(["--version"])
        self.assertEqual(ctx.exception.code, 0)
        self.assertIn("devpulse 1.0.0", buf.getvalue())

    def test_summary_cli_command(self) -> None:
        self._run_cli("task", "add", "Overdue job", "--due", "2020-01-01")
        self._run_cli("timer", "start", "Morning sprint", "--minutes", "25")
        self._run_cli("habit", "add", "Daily code")
        self._run_cli("note", "add", "Quick memo")

        code, out = self._run_cli("summary")
        self.assertEqual(code, 0)
        self.assertIn("DevPulse Summary", out)
        self.assertIn("1 open (1 overdue)", out)
        self.assertIn("Active timer: Morning sprint (25m)", out)
        self.assertIn("Active streak:", out)
        self.assertIn("Vault: 1 notes, 0 snippets", out)

        code, json_out = self._run_cli("summary", "--json")
        self.assertEqual(code, 0)
        self.assertIn('"tasks_overdue": 1', json_out)
        self.assertIn('"active_day_streak":', json_out)

        code, err_out = self._run_cli("summary", "--date", "bad-date")
        self.assertEqual(code, 1)
        self.assertIn("Error:", err_out)

    def test_tags_cli_command(self) -> None:
        code, empty_out = self._run_cli("tags")
        self.assertEqual(code, 0)
        self.assertIn("No tags found.", empty_out)

        self._run_cli("task", "add", "API task", "--tags", "api,backend")
        self._run_cli("note", "add", "API note", "--tags", "api,docs")
        self._run_cli(
            "snippet",
            "add",
            "API snip",
            "--lang",
            "python",
            "--code",
            "pass",
            "--tags",
            "api,python",
        )

        code, out = self._run_cli("tags")
        self.assertEqual(code, 0)
        self.assertIn("api: 3", out)
        self.assertIn("backend: 1", out)

        code, table_out = self._run_cli("tags", "--entity", "notes", "--table")
        self.assertEqual(code, 0)
        self.assertIn("Tag", table_out)
        self.assertIn("docs", table_out)
        self.assertNotIn("backend", table_out)

        code, rename_out = self._run_cli("tags", "--rename", "api", "core")
        self.assertEqual(code, 0)
        self.assertIn("Renamed tag 'api' -> 'core' across 3 items", rename_out)

        code, bad_rename = self._run_cli("tags", "--rename", "core", "core")
        self.assertEqual(code, 1)
        self.assertIn("Error:", bad_rename)

        code, conflict_tags = self._run_cli("tags", "--rename", "core", "alt", "--remove", "core")
        self.assertEqual(code, 1)
        self.assertIn("Error:", conflict_tags)

        code, remove_out = self._run_cli("tags", "--remove", "core")
        self.assertEqual(code, 0)
        self.assertIn("Removed tag 'core' across 3 items", remove_out)

    def test_search_cli_command(self) -> None:
        self._run_cli("task", "add", "Cache layer", "--tags", "redis")
        self._run_cli("note", "add", "Redis tuning", "--body", "Eviction policy")
        self._run_cli("snippet", "add", "Redis ping", "--lang", "python", "--code", "r.ping()")
        self._run_cli("habit", "add", "Review redis logs")

        code, out = self._run_cli("search", "redis")
        self.assertEqual(code, 0)
        self.assertIn("[task] #1 Cache layer", out)
        self.assertIn("[note] #1 Redis tuning", out)
        self.assertIn("[snippet] #1 Redis ping", out)
        self.assertIn("[habit] #1 Review redis logs", out)

        code, table_out = self._run_cli("search", "redis", "--table")
        self.assertEqual(code, 0)
        self.assertIn("Type", table_out)
        self.assertIn("Details", table_out)

        code, json_out = self._run_cli("search", "redis", "--json")
        self.assertEqual(code, 0)
        self.assertIn('"query": "redis"', json_out)
        self.assertIn('"habits":', json_out)

        code, scoped_out = self._run_cli("search", "redis", "--entity", "snippets")
        self.assertEqual(code, 0)
        self.assertIn("[snippet] #1 Redis ping", scoped_out)
        self.assertNotIn("[task]", scoped_out)

        code, empty_out = self._run_cli("search", "nonexistent-needle")
        self.assertEqual(code, 0)
        self.assertIn("No matching items found.", empty_out)

        code, err_out = self._run_cli("search", "   ")
        self.assertEqual(code, 1)
        self.assertIn("Error:", err_out)

    def test_standup_cli_command(self) -> None:
        self._run_cli("task", "add", "Ship standup", "--priority", "high")
        self._run_cli("habit", "add", "Daily review")

        code, md_out = self._run_cli("standup", "--date", "2026-12-18")
        self.assertEqual(code, 0)
        self.assertIn("# Daily Standup (2026-12-18)", md_out)
        self.assertIn("Ship standup", md_out)
        self.assertIn("Daily review", md_out)

        code, json_out = self._run_cli("standup", "--format", "json")
        self.assertEqual(code, 0)
        payload = json.loads(json_out)
        self.assertIn("planned_tasks", payload)

        code, bad_date = self._run_cli("standup", "--date", "not-a-date")
        self.assertEqual(code, 1)
        self.assertIn("Error:", bad_date)

    def test_backlog_stats_and_no_due_unlinked_cli_filters(self) -> None:
        self._run_cli("task", "add", "First no-due")
        self._run_cli("task", "add", "Second dated", "--due", "2026-12-31")
        self._run_cli("task", "done", "2")
        self._run_cli("timer", "log", "Linked focus", "--minutes", "20", "--task-id", "2")
        self._run_cli("timer", "log", "Solo focus", "--minutes", "15")

        code, no_due_out = self._run_cli("task", "list", "--no-due", "--sort", "oldest")
        self.assertEqual(code, 0)
        self.assertIn("First no-due", no_due_out)
        self.assertNotIn("Second dated", no_due_out)

        code, unlinked_out = self._run_cli("timer", "list", "--unlinked")
        self.assertEqual(code, 0)
        self.assertIn("Solo focus", unlinked_out)
        self.assertNotIn("Linked focus", unlinked_out)

        code, conflict_out = self._run_cli("timer", "list", "--task-id", "2", "--unlinked")
        self.assertEqual(code, 1)
        self.assertIn("Error:", conflict_out)

        code, backlog_out = self._run_cli("stats", "backlog")
        self.assertEqual(code, 0)
        self.assertIn("Backlog Health", backlog_out)
        self.assertIn("1 open / 1 done", backlog_out)

        code, backlog_tbl = self._run_cli("stats", "backlog", "--table")
        self.assertEqual(code, 0)
        self.assertIn("Completion rate", backlog_tbl)

        code, backlog_json = self._run_cli("stats", "backlog", "--format", "json")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(backlog_json)["no_due_tasks"], 1)

        code, bad_clear = self._run_cli("task", "clear-done", "--before", "bad-date")
        self.assertEqual(code, 1)
        self.assertIn("Error:", bad_clear)

        code, clear_old = self._run_cli("task", "clear-done", "--before", "2000-01-01")
        self.assertEqual(code, 0)
        self.assertIn("No completed tasks to clear.", clear_old)

        code, clear_all = self._run_cli("task", "clear-done", "--before", "2099-12-31")
        self.assertEqual(code, 0)
        self.assertIn("Cleared 1 completed task.", clear_all)

    def test_velocity_stats_triage_session_sort_and_pending_habits(self) -> None:
        from datetime import datetime, timezone

        today_str = datetime.now(timezone.utc).date().isoformat()
        self._run_cli("task", "add", "Due right now", "--due", today_str)
        self._run_cli("task", "add", "Old backlog", "--due", "2099-01-01")
        self._run_cli("timer", "log", "Short sprint", "--minutes", "15")
        self._run_cli("timer", "log", "Deep sprint", "--minutes", "60")
        self._run_cli("habit", "add", "Done today")
        self._run_cli("habit", "add", "Still pending")
        self._run_cli("habit", "check", "1")

        code, due_today_out = self._run_cli("task", "list", "--due-today")
        self.assertEqual(code, 0)
        self.assertIn("Due right now", due_today_out)
        self.assertNotIn("Old backlog", due_today_out)

        code, bad_stale = self._run_cli("task", "list", "--stale", "0")
        self.assertEqual(code, 1)
        self.assertIn("Error:", bad_stale)

        code, sorted_timer = self._run_cli("timer", "list", "--sort", "longest")
        self.assertEqual(code, 0)
        self.assertLess(sorted_timer.index("Deep sprint"), sorted_timer.index("Short sprint"))

        code, pending_list = self._run_cli("habit", "list", "--pending")
        self.assertEqual(code, 0)
        self.assertIn("Still pending", pending_list)
        self.assertNotIn("Done today", pending_list)

        code, pending_streak = self._run_cli("habit", "streak", "--pending", "--table")
        self.assertEqual(code, 0)
        self.assertIn("Still pending", pending_streak)
        self.assertNotIn("Done today", pending_streak)

        code, vel_out = self._run_cli("stats", "velocity", "--weeks", "2")
        self.assertEqual(code, 0)
        self.assertIn("Weekly Velocity (2w:", vel_out)

        code, vel_table = self._run_cli("stats", "velocity", "--weeks", "2", "--table")
        self.assertEqual(code, 0)
        self.assertIn("Avg Lead", vel_table)

        code, vel_json = self._run_cli("stats", "velocity", "--weeks", "2", "--format", "json")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(vel_json)["total_focus_minutes"], 75)

        code, bad_vel = self._run_cli("stats", "velocity", "--weeks", "0")
        self.assertEqual(code, 1)
        self.assertIn("Error:", bad_vel)

    def test_focus_distribution_vault_sort_habit_show_and_check_all_cli(self) -> None:
        self._run_cli("task", "add", "First completed")
        self._run_cli("task", "add", "Second completed")
        self._run_cli("task", "done", "1")
        self._run_cli("task", "done", "2")

        code, comp_out = self._run_cli(
            "task",
            "list",
            "--completed-since",
            "2020-01-01",
            "--sort",
            "completed",
        )
        self.assertEqual(code, 0)
        self.assertIn("Second completed", comp_out)

        code, bad_comp = self._run_cli(
            "task", "list", "--completed-since", "2026-12-01", "--status", "todo"
        )
        self.assertEqual(code, 1)
        self.assertIn("Error:", bad_comp)

        self._run_cli("timer", "log", "Quick note", "--minutes", "10")
        self._run_cli("timer", "log", "Deep session", "--minutes", "60")

        code, min_out = self._run_cli("timer", "list", "--min-minutes", "30")
        self.assertEqual(code, 0)
        self.assertIn("Deep session", min_out)
        self.assertNotIn("Quick note", min_out)

        code, dist_out = self._run_cli("stats", "focus", "--distribution")
        self.assertEqual(code, 0)
        self.assertIn("<15m (quick): 1 sessions", dist_out)
        self.assertIn("60m+ (deep): 1 sessions", dist_out)

        code, dist_tbl = self._run_cli("stats", "focus", "--distribution", "--table")
        self.assertEqual(code, 0)
        self.assertIn("Time Share", dist_tbl)

        code, dist_json = self._run_cli("stats", "focus", "--distribution", "--format", "json")
        self.assertEqual(code, 0)
        self.assertEqual(len(json.loads(dist_json)["items"]), 4)

        code, conflict_focus = self._run_cli("stats", "focus", "--summary", "--distribution")
        self.assertEqual(code, 1)
        self.assertIn("Error:", conflict_focus)

        self._run_cli("note", "add", "Zebra memo")
        self._run_cli("note", "add", "Alpha memo")
        code, note_sorted = self._run_cli("note", "list", "--sort", "title")
        self.assertEqual(code, 0)
        self.assertLess(note_sorted.index("Alpha memo"), note_sorted.index("Zebra memo"))

        self._run_cli("snippet", "add", "Zebra snip", "--lang", "python", "--code", "z = 1")
        self._run_cli("snippet", "add", "Alpha snip", "--lang", "bash", "--code", "echo a")
        code, snip_sorted = self._run_cli("snippet", "list", "--sort", "language")
        self.assertEqual(code, 0)
        self.assertLess(snip_sorted.index("Alpha snip"), snip_sorted.index("Zebra snip"))

        self._run_cli("habit", "add", "Code daily", "--target", "5")
        self._run_cli("habit", "add", "Read docs", "--target", "4")
        code, check_all_out = self._run_cli("habit", "check-all", "--date", "2026-12-20")
        self.assertEqual(code, 0)
        self.assertIn("Checked in 2 habits for 2026-12-20.", check_all_out)

        code, check_again = self._run_cli("habit", "check-all", "--date", "2026-12-20")
        self.assertEqual(code, 0)
        self.assertIn("No pending habits to check in for 2026-12-20.", check_again)

        code, show_out = self._run_cli("habit", "show", "1", "--as-of", "2026-12-20")
        self.assertEqual(code, 0)
        self.assertIn("# Habit #1: Code daily", show_out)
        self.assertIn("Target: 5/week", show_out)
        self.assertIn("Last checked: 2026-12-20", show_out)

        code, missing_show = self._run_cli("habit", "show", "999")
        self.assertEqual(code, 1)
        self.assertIn("Error:", missing_show)

    def test_vault_stats_habit_uncheck_all_search_sort_and_max_minutes_cli(self) -> None:
        self._run_cli("task", "add", "Zeta task")
        self._run_cli("task", "add", "Alpha task")
        code, task_title = self._run_cli("task", "list", "--sort", "title")
        self.assertEqual(code, 0)
        self.assertLess(task_title.index("Alpha task"), task_title.index("Zeta task"))

        self._run_cli("timer", "log", "Quick sync", "--minutes", "10")
        self._run_cli("timer", "log", "Deep work", "--minutes", "60")
        code, max_out = self._run_cli("timer", "list", "--max-minutes", "20")
        self.assertEqual(code, 0)
        self.assertIn("Quick sync", max_out)
        self.assertNotIn("Deep work", max_out)

        self._run_cli("habit", "add", "Zeta read", "--target", "4")
        self._run_cli("habit", "add", "Alpha code", "--target", "7")
        self._run_cli("habit", "check-all", "--date", "2026-12-20")

        code, habit_sorted = self._run_cli("habit", "list", "--sort", "name")
        self.assertEqual(code, 0)
        self.assertLess(habit_sorted.index("Alpha code"), habit_sorted.index("Zeta read"))

        code, habit_searched = self._run_cli(
            "habit", "streak", "--search", "alpha", "--sort", "streak", "--as-of", "2026-12-20"
        )
        self.assertEqual(code, 0)
        self.assertIn("Alpha code", habit_searched)
        self.assertNotIn("Zeta read", habit_searched)

        code, uncheck_all = self._run_cli("habit", "uncheck-all", "--date", "2026-12-20")
        self.assertEqual(code, 0)
        self.assertIn("Removed 2 habit check-ins for 2026-12-20.", uncheck_all)

        code, uncheck_empty = self._run_cli("habit", "uncheck-all", "--date", "2026-12-20")
        self.assertEqual(code, 0)
        self.assertIn("No habit check-ins to remove for 2026-12-20.", uncheck_empty)

        self._run_cli("note", "add", "Vault note", "--body", "Summary", "--tags", "docs")
        self._run_cli("snippet", "add", "Hello", "--lang", "python", "--code", "print(1)", "--tags", "py")

        code, vault_out = self._run_cli("stats", "vault", "--days", "30")
        self.assertEqual(code, 0)
        self.assertIn("Knowledge Vault (30d:", vault_out)
        self.assertIn("python: 1 snippets (100.0%)", vault_out)

        code, vault_tbl = self._run_cli("stats", "vault", "--table")
        self.assertEqual(code, 0)
        self.assertIn("Distinct languages", vault_tbl)

        code, vault_json = self._run_cli("stats", "vault", "--format", "json")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(vault_json)["total_items"], 2)

        code, bad_vault = self._run_cli("stats", "vault", "--days", "0")
        self.assertEqual(code, 1)
        self.assertIn("Error:", bad_vault)


if __name__ == "__main__":
    unittest.main()
