"""End-to-end integration tests for DevPulse CLI and persistence."""

from __future__ import annotations

import csv
import io
import json
import os
import tempfile
import threading
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from urllib.request import Request, urlopen

from devpulse.cli import main
from devpulse.config import Config
from devpulse.server import create_server
from devpulse.storage import Storage


class DevPulseIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.prev_env = os.environ.get("DEVPULSE_DATA_DIR")
        os.environ["DEVPULSE_DATA_DIR"] = self.tmp_dir.name

    def tearDown(self) -> None:
        if self.prev_env is None:
            os.environ.pop("DEVPULSE_DATA_DIR", None)
        else:
            os.environ["DEVPULSE_DATA_DIR"] = self.prev_env
        self.tmp_dir.cleanup()

    def _run(self, *args: str) -> tuple[int, str]:
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = main(list(args))
        return code, buf.getvalue()

    def test_end_to_end_productivity_workflow(self) -> None:
        # 1. Create tasks and complete one
        self.assertEqual(
            self._run("task", "add", "Implement API", "--priority", "high", "--tags", "api")[0],
            0,
        )
        self.assertEqual(self._run("task", "add", "Write guide", "--due", "2026-12-25")[0], 0)
        self.assertEqual(self._run("task", "done", "1")[0], 0)

        # 2. Run a linked focus session and log another
        self.assertEqual(
            self._run("timer", "start", "API coding", "--minutes", "25", "--task-id", "1")[0],
            0,
        )
        self.assertEqual(self._run("timer", "stop", "--minutes", "30")[0], 0)
        self.assertEqual(self._run("timer", "log", "Review PR", "--minutes", "15")[0], 0)

        # 3. Record note and snippet
        self.assertEqual(
            self._run("note", "add", "Retro", "--body", "Smooth sprint", "--tags", "team")[0],
            0,
        )
        self.assertEqual(
            self._run(
                "snippet",
                "add",
                "Read file",
                "--lang",
                "python",
                "--code",
                "Path('a').read_text()",
            )[0],
            0,
        )

        # 4. Track a multi-day habit streak
        self.assertEqual(self._run("habit", "add", "Deep work", "--target", "5")[0], 0)
        self.assertEqual(self._run("habit", "check", "1", "--date", "2026-12-17")[0], 0)
        self.assertEqual(self._run("habit", "check", "1", "--date", "2026-12-18")[0], 0)
        code, streak_out = self._run("habit", "streak", "--as-of", "2026-12-18", "--table")
        self.assertEqual(code, 0)
        self.assertIn("2d", streak_out)

        # 5. Export full JSON & CSV backups
        json_backup = Path(self.tmp_dir.name) / "devpulse.json"
        self.assertEqual(
            self._run("export", "--format", "json", "--output", str(json_backup))[0],
            0,
        )
        snapshot = json.loads(json_backup.read_text(encoding="utf-8"))
        self.assertEqual(len(snapshot["tasks"]), 2)
        self.assertEqual(len(snapshot["sessions"]), 2)
        self.assertEqual(len(snapshot["notes"]), 1)
        self.assertEqual(len(snapshot["snippets"]), 1)
        self.assertEqual(len(snapshot["habits"]), 1)
        self.assertEqual(len(snapshot["habit_logs"]), 2)

        code, csv_out = self._run("export", "--format", "csv")
        self.assertEqual(code, 0)
        rows = list(csv.reader(io.StringIO(csv_out)))
        self.assertGreaterEqual(len(rows), 7)

        # 6. Export weekly stats JSON
        code, stats_json = self._run("stats", "export", "--period", "weekly", "--format", "json")
        self.assertEqual(code, 0)
        parsed_stats = json.loads(stats_json)
        self.assertEqual(parsed_stats["tasks_completed"], 1)
        self.assertEqual(parsed_stats["focus_minutes"], 45)
        self.assertEqual(parsed_stats["active_habits"], 1)

        # 7. Generate shell completions
        for shell in ("bash", "zsh", "powershell"):
            code, script = self._run("completion", shell)
            self.assertEqual(code, 0)
            self.assertIn("devpulse", script)

    def test_cli_and_web_dashboard_round_trip(self) -> None:
        self.assertEqual(self._run("task", "add", "CLI seeded task", "--priority", "high")[0], 0)
        self.assertEqual(self._run("timer", "log", "CLI sprint", "--minutes", "25")[0], 0)
        self.assertEqual(self._run("habit", "add", "Ship code", "--target", "5")[0], 0)

        storage = Storage(Config.from_env().db_path)
        server = create_server(storage, host="127.0.0.1", port=0, quiet=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_port}"
        try:
            with urlopen(f"{base}/", timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                self.assertIn("Productivity Dashboard", resp.read().decode("utf-8"))

            req = Request(
                f"{base}/api/tasks",
                data=json.dumps({"title": "HTTP created task", "tags": ["web"]}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urlopen(req, timeout=5) as resp:
                self.assertEqual(resp.status, 201)
                created = json.loads(resp.read().decode("utf-8"))["task"]

            done_req = Request(f"{base}/api/tasks/{created['id']}/done", method="POST")
            with urlopen(done_req, timeout=5) as resp:
                self.assertEqual(resp.status, 200)

            check_req = Request(
                f"{base}/api/habits/1/check",
                data=b"{}",
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urlopen(check_req, timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                self.assertEqual(json.loads(resp.read().decode("utf-8"))["current_streak"], 1)

            with urlopen(f"{base}/api/stats/trends?days=7", timeout=5) as resp:
                trends = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(trends["focus_minutes"], 25)
                self.assertEqual(trends["tasks_completed"], 1)
                self.assertEqual(trends["habit_checkins"], 1)

            with urlopen(f"{base}/api/export?format=json", timeout=5) as resp:
                snapshot = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(len(snapshot["tasks"]), 2)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

        code, out = self._run("task", "list", "--status", "done")
        self.assertEqual(code, 0)
        self.assertIn("HTTP created task", out)

    def test_edit_uncheck_overdue_and_summary_round_trip(self) -> None:
        self.assertEqual(
            self._run("task", "add", "Late bug", "--due", "2020-01-01")[0], 0
        )
        code, overdue_out = self._run("task", "list", "--overdue")
        self.assertEqual(code, 0)
        self.assertIn("Late bug", overdue_out)

        self.assertEqual(
            self._run(
                "task", "edit", "1", "--title", "Fixed bug", "--clear-due"
            )[0],
            0,
        )
        self.assertEqual(self._run("task", "done", "1")[0], 0)
        self.assertEqual(self._run("task", "reopen", "1")[0], 0)

        self.assertEqual(self._run("note", "add", "Initial", "--body", "v1")[0], 0)
        self.assertEqual(
            self._run(
                "snippet", "add", "Echo", "--lang", "bash", "--code", "echo hi"
            )[0],
            0,
        )
        self.assertEqual(self._run("habit", "add", "Daily review", "--target", "5")[0], 0)
        self.assertEqual(self._run("habit", "check", "1", "--date", "2026-12-20")[0], 0)
        self.assertEqual(self._run("timer", "log", "Quick sync", "--minutes", "15")[0], 0)

        storage = Storage(Config.from_env().db_path)
        server = create_server(storage, host="127.0.0.1", port=0, quiet=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_port}"
        try:
            patch_note = Request(
                f"{base}/api/notes/1",
                data=json.dumps({"title": "Refined", "body": "v2"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="PATCH",
            )
            with urlopen(patch_note, timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                self.assertEqual(json.loads(resp.read().decode("utf-8"))["note"]["title"], "Refined")

            with urlopen(f"{base}/api/snippets/languages", timeout=5) as resp:
                langs = json.loads(resp.read().decode("utf-8"))["languages"]
                self.assertEqual(langs, [{"language": "bash", "count": 1}])

            uncheck_req = Request(
                f"{base}/api/habits/1/uncheck",
                data=json.dumps({"date": "2026-12-20"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urlopen(uncheck_req, timeout=5) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
                self.assertTrue(payload["removed"])
                self.assertEqual(payload["weekly_checkins"], 0)

            del_timer = Request(f"{base}/api/timer/1", method="DELETE")
            with urlopen(del_timer, timeout=5) as resp:
                self.assertEqual(resp.status, 200)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

        code, summary_json = self._run("summary", "--json")
        self.assertEqual(code, 0)
        summary = json.loads(summary_json)
        self.assertEqual(summary["counts"]["tasks_open"], 1)
        self.assertEqual(summary["counts"]["tasks_overdue"], 0)
        self.assertEqual(summary["counts"]["notes"], 1)
        self.assertEqual(summary["counts"]["snippets"], 1)

        code, trends_out = self._run("stats", "trends", "--days", "7")
        self.assertEqual(code, 0)
        self.assertIn("Trend Stats (7d:", trends_out)

    def test_tags_habit_edit_task_show_and_focus_breakdown_round_trip(self) -> None:
        self.assertEqual(
            self._run(
                "task",
                "add",
                "Refactor parser",
                "--priority",
                "high",
                "--tags",
                "cli,core",
            )[0],
            0,
        )
        self.assertEqual(
            self._run("task", "add", "Ship release", "--tags", "release")[0],
            0,
        )
        self.assertEqual(self._run("task", "done", "1")[0], 0)
        self.assertEqual(
            self._run("timer", "log", "Parser sprint", "--minutes", "40", "--task-id", "1")[0],
            0,
        )
        self.assertEqual(
            self._run("note", "add", "Parser notes", "--tags", "cli,docs")[0],
            0,
        )
        self.assertEqual(self._run("habit", "add", "Code daily", "--target", "5")[0], 0)
        self.assertEqual(
            self._run("habit", "edit", "1", "--name", "Deep code daily", "--target", "6")[0],
            0,
        )

        code, task_show_out = self._run("task", "show", "1")
        self.assertEqual(code, 0)
        self.assertIn("# Task #1: Refactor parser", task_show_out)
        self.assertIn("Focus: 1 completed sessions (40m)", task_show_out)

        code, tags_out = self._run("tags", "--table")
        self.assertEqual(code, 0)
        self.assertIn("cli", tags_out)
        self.assertIn("2", tags_out)

        code, focus_out = self._run("stats", "focus", "--table")
        self.assertEqual(code, 0)
        self.assertIn("Refactor parser", focus_out)
        self.assertIn("40", focus_out)

        storage = Storage(Config.from_env().db_path)
        server = create_server(storage, host="127.0.0.1", port=0, quiet=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_port}"
        try:
            with urlopen(f"{base}/api/timer/1", timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                self.assertEqual(
                    json.loads(resp.read().decode("utf-8"))["session"]["duration_minutes"],
                    40,
                )

            with urlopen(f"{base}/api/tags", timeout=5) as resp:
                tags_payload = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(tags_payload["tags"][0], {"tag": "cli", "count": 2})

            with urlopen(f"{base}/api/stats/focus-by-task", timeout=5) as resp:
                focus_payload = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(focus_payload["items"][0]["task_id"], 1)
                self.assertEqual(focus_payload["items"][0]["minutes"], 40)

            patch_habit = Request(
                f"{base}/api/habits/1",
                data=json.dumps({"target_per_week": 7}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="PATCH",
            )
            with urlopen(patch_habit, timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                self.assertEqual(
                    json.loads(resp.read().decode("utf-8"))["habit"]["target_per_week"],
                    7,
                )

            with urlopen(f"{base}/api/summary", timeout=5) as resp:
                summary = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(summary["counts"]["task_completion_rate"], 50.0)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_priority_filters_timer_edit_single_gets_and_priority_stats_round_trip(
        self,
    ) -> None:
        self.assertEqual(
            self._run("task", "add", "Critical fix", "--priority", "high", "--due", "2020-01-01")[0],
            0,
        )
        self.assertEqual(
            self._run("task", "add", "Routine chore", "--priority", "low")[0],
            0,
        )
        self.assertEqual(self._run("timer", "log", "Initial work", "--minutes", "15")[0], 0)
        self.assertEqual(
            self._run(
                "timer", "edit", "1", "--label", "Critical patch", "--minutes", "35", "--task-id", "1"
            )[0],
            0,
        )
        self.assertEqual(
            self._run("note", "add", "Patch notes", "--body", "Fixed root cause")[0],
            0,
        )
        self.assertEqual(
            self._run("snippet", "add", "Quick check", "--lang", "python", "--code", "assert True")[0],
            0,
        )
        self.assertEqual(self._run("habit", "add", "Code review", "--target", "5")[0], 0)
        self.assertEqual(self._run("habit", "check", "1")[0], 0)

        code, prio_list = self._run("task", "list", "--priority", "high")
        self.assertEqual(code, 0)
        self.assertIn("Critical fix", prio_list)
        self.assertNotIn("Routine chore", prio_list)

        code, prio_stats = self._run("stats", "priorities", "--table")
        self.assertEqual(code, 0)
        self.assertIn("Priority | Open | Done | Overdue | Total", prio_stats)

        code, focus_md = self._run("stats", "focus", "--format", "md")
        self.assertEqual(code, 0)
        self.assertIn("#1 Critical fix: 35m (1 sessions)", focus_md)

        code, summary_json = self._run("summary", "--json")
        self.assertEqual(code, 0)
        self.assertGreaterEqual(json.loads(summary_json)["active_day_streak"], 1)

        storage = Storage(Config.from_env().db_path)
        server = create_server(storage, host="127.0.0.1", port=0, quiet=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_port}"
        try:
            with urlopen(f"{base}/api/tasks?priority=high", timeout=5) as resp:
                tasks = json.loads(resp.read().decode("utf-8"))["tasks"]
                self.assertEqual([t["title"] for t in tasks], ["Critical fix"])

            patch_timer = Request(
                f"{base}/api/timer/1",
                data=json.dumps({"minutes": 40}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="PATCH",
            )
            with urlopen(patch_timer, timeout=5) as resp:
                self.assertEqual(
                    json.loads(resp.read().decode("utf-8"))["session"]["duration_minutes"],
                    40,
                )

            with urlopen(f"{base}/api/notes/1", timeout=5) as resp:
                self.assertEqual(
                    json.loads(resp.read().decode("utf-8"))["note"]["title"],
                    "Patch notes",
                )

            with urlopen(f"{base}/api/snippets/1", timeout=5) as resp:
                self.assertEqual(
                    json.loads(resp.read().decode("utf-8"))["snippet"]["title"],
                    "Quick check",
                )

            with urlopen(f"{base}/api/habits/1", timeout=5) as resp:
                self.assertEqual(
                    json.loads(resp.read().decode("utf-8"))["habit"]["name"],
                    "Code review",
                )

            with urlopen(f"{base}/api/stats/priorities", timeout=5) as resp:
                prio_items = json.loads(resp.read().decode("utf-8"))["items"]
                self.assertEqual(prio_items[0]["priority"], "high")
                self.assertEqual(prio_items[0]["overdue"], 1)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_due_soon_clear_done_search_and_habit_stats_round_trip(self) -> None:
        from datetime import datetime, timedelta, timezone

        today = datetime.now(timezone.utc).date()
        soon_due = (today + timedelta(days=2)).isoformat()
        far_due = (today + timedelta(days=20)).isoformat()

        self.assertEqual(
            self._run(
                "task",
                "add",
                "Ship search API",
                "--priority",
                "high",
                "--tags",
                "search,api",
                "--due",
                soon_due,
            )[0],
            0,
        )
        self.assertEqual(
            self._run("task", "add", "Long term task", "--due", far_due)[0],
            0,
        )
        self.assertEqual(self._run("task", "add", "Done cleanup")[0], 0)
        self.assertEqual(self._run("task", "done", "3")[0], 0)

        code, due_soon_out = self._run("task", "list", "--due-soon")
        self.assertEqual(code, 0)
        self.assertIn("Ship search API", due_soon_out)
        self.assertNotIn("Long term task", due_soon_out)

        self.assertEqual(
            self._run("note", "add", "Search architecture", "--body", "Index tags")[0],
            0,
        )
        self.assertEqual(
            self._run(
                "snippet",
                "add",
                "Search query",
                "--lang",
                "sql",
                "--code",
                "SELECT * FROM tasks WHERE title LIKE ?",
            )[0],
            0,
        )
        self.assertEqual(self._run("habit", "add", "Search log review", "--target", "1")[0], 0)
        self.assertEqual(self._run("habit", "check", "1")[0], 0)

        code, search_json = self._run("search", "search", "--json")
        self.assertEqual(code, 0)
        search_payload = json.loads(search_json)
        self.assertEqual(len(search_payload["tasks"]), 1)
        self.assertEqual(len(search_payload["notes"]), 1)
        self.assertEqual(len(search_payload["snippets"]), 1)
        self.assertEqual(len(search_payload["habits"]), 1)

        code, habit_stats_out = self._run("stats", "habits", "--table")
        self.assertEqual(code, 0)
        self.assertIn("on-track", habit_stats_out)

        code, prio_md = self._run("stats", "priorities", "--format", "md")
        self.assertEqual(code, 0)
        self.assertIn("# Task Priority Breakdown", prio_md)

        storage = Storage(Config.from_env().db_path)
        server = create_server(storage, host="127.0.0.1", port=0, quiet=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_port}"
        try:
            with urlopen(f"{base}/api/tasks?due_within=7", timeout=5) as resp:
                due_tasks = json.loads(resp.read().decode("utf-8"))["tasks"]
                self.assertEqual([t["title"] for t in due_tasks], ["Ship search API"])

            with urlopen(f"{base}/api/search?q=search", timeout=5) as resp:
                api_search = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(len(api_search["tasks"]), 1)
                self.assertEqual(len(api_search["habits"]), 1)

            with urlopen(f"{base}/api/stats/habits", timeout=5) as resp:
                habits_items = json.loads(resp.read().decode("utf-8"))["items"]
                self.assertTrue(habits_items[0]["on_track"])

            with urlopen(f"{base}/api/summary", timeout=5) as resp:
                summary = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(summary["counts"]["tasks_due_soon"], 1)
                self.assertEqual(summary["counts"]["habits_on_track"], 1)

            clear_req = Request(f"{base}/api/tasks/clear-done", method="POST")
            with urlopen(clear_req, timeout=5) as resp:
                self.assertEqual(json.loads(resp.read().decode("utf-8"))["deleted"], 1)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

        code, clear_again = self._run("task", "clear-done")
        self.assertEqual(code, 0)
        self.assertIn("No completed tasks to clear.", clear_again)

    def test_habit_logs_focus_by_tag_search_entity_and_habit_export_round_trip(
        self,
    ) -> None:
        self.assertEqual(
            self._run("task", "add", "Tag sprint task", "--tags", "api,perf")[0], 0
        )
        self.assertEqual(
            self._run("timer", "log", "Perf profiling", "--minutes", "35", "--task-id", "1")[0],
            0,
        )
        self.assertEqual(
            self._run("note", "add", "Perf baseline", "--body", "API latency 12ms")[0], 0
        )
        self.assertEqual(self._run("habit", "add", "Benchmark daily", "--target", "5")[0], 0)
        self.assertEqual(self._run("habit", "check", "1", "--date", "2026-12-17")[0], 0)
        self.assertEqual(self._run("habit", "check", "1", "--date", "2026-12-18")[0], 0)

        code, logs_out = self._run("habit", "logs", "1", "--limit", "1")
        self.assertEqual(code, 0)
        self.assertIn("2026-12-18", logs_out)
        self.assertNotIn("2026-12-17", logs_out)

        code, tag_focus_md = self._run("stats", "focus", "--by-tag", "--format", "md")
        self.assertEqual(code, 0)
        self.assertIn("- api: 35m (1 sessions)", tag_focus_md)

        code, habit_export_md = self._run(
            "stats", "habits", "--as-of", "2026-12-18", "--format", "md"
        )
        self.assertEqual(code, 0)
        self.assertIn("#1 Benchmark daily: 2/5", habit_export_md)

        code, note_list_search = self._run("note", "list", "--search", "latency")
        self.assertEqual(code, 0)
        self.assertIn("Perf baseline", note_list_search)

        code, scoped_search = self._run("search", "perf", "--entity", "notes", "--json")
        self.assertEqual(code, 0)
        scoped_payload = json.loads(scoped_search)
        self.assertEqual(scoped_payload["entity"], "notes")
        self.assertEqual(len(scoped_payload["notes"]), 1)
        self.assertEqual(scoped_payload["tasks"], [])

        storage = Storage(Config.from_env().db_path)
        server = create_server(storage, host="127.0.0.1", port=0, quiet=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_port}"
        try:
            with urlopen(f"{base}/api/habits/1/logs?limit=2", timeout=5) as resp:
                logs_payload = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(
                    [entry["logged_date"] for entry in logs_payload["logs"]],
                    ["2026-12-18", "2026-12-17"],
                )

            with urlopen(f"{base}/api/stats/focus-by-tag", timeout=5) as resp:
                tag_items = json.loads(resp.read().decode("utf-8"))["items"]
                self.assertEqual(
                    {item["tag"] for item in tag_items},
                    {"api", "perf"},
                )

            with urlopen(f"{base}/api/search?q=perf&entity=tasks", timeout=5) as resp:
                task_search = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(len(task_search["tasks"]), 1)
                self.assertEqual(task_search["notes"], [])
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_tag_breakdown_rename_and_date_range_round_trip(self) -> None:
        self.assertEqual(
            self._run("task", "add", "Refactor auth", "--tags", "legacy,backend")[0], 0
        )
        self.assertEqual(
            self._run("note", "add", "Auth notes", "--tags", "legacy")[0], 0
        )
        self.assertEqual(
            self._run(
                "snippet",
                "add",
                "JWT check",
                "--lang",
                "python",
                "--code",
                "return True",
                "--tags",
                "legacy",
            )[0],
            0,
        )
        self.assertEqual(
            self._run("timer", "log", "Auth audit", "--minutes", "25", "--task-id", "1")[0],
            0,
        )
        self.assertEqual(self._run("habit", "add", "Daily review", "--target", "5")[0], 0)
        self.assertEqual(self._run("habit", "check", "1", "--date", "2026-12-16")[0], 0)
        self.assertEqual(self._run("habit", "check", "1", "--date", "2026-12-18")[0], 0)

        code, tag_stats_md = self._run("stats", "tags", "--format", "md")
        self.assertEqual(code, 0)
        self.assertIn("- legacy: 1 open / 0 done tasks, 1 notes, 1 snippets, 25m focus", tag_stats_md)

        code, rename_out = self._run("tags", "--rename", "legacy", "auth-v2")
        self.assertEqual(code, 0)
        self.assertIn("across 3 items", rename_out)

        code, logs_out = self._run(
            "habit", "logs", "1", "--since", "2026-12-17", "--until", "2026-12-19"
        )
        self.assertEqual(code, 0)
        self.assertIn("2026-12-18", logs_out)
        self.assertNotIn("2026-12-16", logs_out)

        storage = Storage(Config.from_env().db_path)
        server = create_server(storage, host="127.0.0.1", port=0, quiet=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_port}"
        try:
            with urlopen(f"{base}/api/stats/tags", timeout=5) as resp:
                tag_items = json.loads(resp.read().decode("utf-8"))["items"]
                self.assertEqual(tag_items[0]["tag"], "auth-v2")
                self.assertEqual(tag_items[0]["total_items"], 3)
                self.assertEqual(tag_items[0]["focus_minutes"], 25)

            rename_req = Request(
                f"{base}/api/tags/rename",
                data=json.dumps({"old_tag": "auth-v2", "new_tag": "security"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urlopen(rename_req, timeout=5) as resp:
                rename_payload = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(rename_payload["updated"]["total"], 3)

            with urlopen(
                f"{base}/api/habits/1/logs?since=2026-12-15&until=2026-12-17", timeout=5
            ) as resp:
                logs_payload = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(
                    [entry["logged_date"] for entry in logs_payload["logs"]],
                    ["2026-12-16"],
                )
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_snapshot_import_focus_overview_and_vault_date_filters_round_trip(
        self,
    ) -> None:
        self.assertEqual(
            self._run("task", "add", "Migrate backup", "--priority", "high", "--tags", "ops")[0],
            0,
        )
        self.assertEqual(
            self._run("timer", "log", "Backup work", "--minutes", "30", "--task-id", "1")[0],
            0,
        )
        self.assertEqual(self._run("timer", "start", "Aborted sprint", "--minutes", "15")[0], 0)
        self.assertEqual(self._run("timer", "stop")[0], 0)
        self.assertEqual(
            self._run("note", "add", "Backup runbook", "--body", "Verify checksums", "--tags", "ops")[0],
            0,
        )
        self.assertEqual(
            self._run(
                "snippet",
                "add",
                "Dump DB",
                "--lang",
                "bash",
                "--code",
                "sqlite3 devpulse.db .dump",
                "--tags",
                "ops",
            )[0],
            0,
        )
        self.assertEqual(self._run("habit", "add", "Verify backups", "--target", "5")[0], 0)
        self.assertEqual(self._run("habit", "check", "1", "--date", "2026-12-20")[0], 0)

        code, overview_json = self._run("stats", "focus", "--summary", "--format", "json")
        self.assertEqual(code, 0)
        overview = json.loads(overview_json)
        self.assertEqual(overview["completed_sessions"], 1)
        self.assertEqual(overview["stopped_sessions"], 1)
        self.assertEqual(overview["linked_minutes"], 30)

        code, note_filtered = self._run("note", "list", "--since", "2020-01-01")
        self.assertEqual(code, 0)
        self.assertIn("Backup runbook", note_filtered)

        backup_file = Path(self.tmp_dir.name) / "workspace-backup.json"
        self.assertEqual(
            self._run("export", "--format", "json", "--output", str(backup_file))[0], 0
        )

        with tempfile.TemporaryDirectory() as restore_dir:
            prev_dir = os.environ["DEVPULSE_DATA_DIR"]
            os.environ["DEVPULSE_DATA_DIR"] = restore_dir
            try:
                code, dry_out = self._run("import", str(backup_file), "--dry-run", "--json")
                self.assertEqual(code, 0)
                self.assertEqual(json.loads(dry_out)["total_imported"], 7)

                code, imp_out = self._run("import", str(backup_file))
                self.assertEqual(code, 0)
                self.assertIn("Imported 7 items", imp_out)

                storage = Storage(Config.from_env().db_path)
                server = create_server(storage, host="127.0.0.1", port=0, quiet=True)
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                base = f"http://127.0.0.1:{server.server_port}"
                try:
                    with urlopen(f"{base}/api/stats/focus-overview", timeout=5) as resp:
                        api_overview = json.loads(resp.read().decode("utf-8"))
                        self.assertEqual(api_overview["completed_sessions"], 1)
                        self.assertEqual(api_overview["stopped_sessions"], 1)
                        self.assertEqual(api_overview["linked_minutes"], 30)

                    with urlopen(f"{base}/api/notes?since=2020-01-01", timeout=5) as resp:
                        notes = json.loads(resp.read().decode("utf-8"))["notes"]
                        self.assertEqual([n["title"] for n in notes], ["Backup runbook"])

                    with urlopen(f"{base}/api/snippets?since=2020-01-01", timeout=5) as resp:
                        snips = json.loads(resp.read().decode("utf-8"))["snippets"]
                        self.assertEqual([s["title"] for s in snips], ["Dump DB"])

                    import_req = Request(
                        f"{base}/api/import",
                        data=json.dumps(
                            {
                                "snapshot": {
                                    "tasks": [{"title": "Post-restore task", "priority": "medium"}]
                                }
                            }
                        ).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with urlopen(import_req, timeout=5) as resp:
                        res = json.loads(resp.read().decode("utf-8"))
                        self.assertEqual(res["tasks"], 1)
                finally:
                    server.shutdown()
                    server.server_close()
                    thread.join(timeout=2)
            finally:
                os.environ["DEVPULSE_DATA_DIR"] = prev_dir

    def test_activity_heatmap_tag_removal_and_timer_cleanup_round_trip(self) -> None:
        self.assertEqual(
            self._run("task", "add", "Audit tags", "--tags", "legacy,core")[0], 0
        )
        self.assertEqual(
            self._run("note", "add", "Tag memo", "--tags", "legacy,docs")[0], 0
        )
        self.assertEqual(
            self._run(
                "timer",
                "log",
                "Backdated sprint",
                "--minutes",
                "40",
                "--task-id",
                "1",
                "--date",
                "2026-12-18",
            )[0],
            0,
        )
        self.assertEqual(
            self._run("timer", "start", "Stopped run", "--minutes", "10")[0], 0
        )
        self.assertEqual(self._run("timer", "stop")[0], 0)

        code, cleared_out = self._run("timer", "clear-stopped")
        self.assertEqual(code, 0)
        self.assertIn("Cleared 1 stopped focus session.", cleared_out)

        code, activity_json = self._run(
            "stats",
            "activity",
            "--days",
            "3",
            "--end-date",
            "2026-12-18",
            "--format",
            "json",
        )
        self.assertEqual(code, 0)
        activity_items = json.loads(activity_json)["items"]
        self.assertEqual(len(activity_items), 3)
        self.assertEqual(activity_items[-1]["focus_minutes"], 40)
        self.assertEqual(activity_items[-1]["level"], 4)

        code, removed_out = self._run("tags", "--remove", "legacy")
        self.assertEqual(code, 0)
        self.assertIn("Removed tag 'legacy' across 2 items", removed_out)

        storage = Storage(Config.from_env().db_path)
        server = create_server(storage, host="127.0.0.1", port=0, quiet=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_port}"
        try:
            with urlopen(
                f"{base}/api/stats/activity?days=3&end_date=2026-12-18", timeout=5
            ) as resp:
                api_activity = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(api_activity["window_days"], 3)
                self.assertEqual(api_activity["items"][-1]["focus_minutes"], 40)

            log_req = Request(
                f"{base}/api/timer/log",
                data=json.dumps(
                    {
                        "label": "API backdated",
                        "minutes": 20,
                        "date": "2026-12-17",
                    }
                ).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urlopen(log_req, timeout=5) as resp:
                logged = json.loads(resp.read().decode("utf-8"))["session"]
                self.assertTrue(logged["started_at"].startswith("2026-12-17"))

            remove_req = Request(
                f"{base}/api/tags/remove",
                data=json.dumps({"tag": "docs"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urlopen(remove_req, timeout=5) as resp:
                removed = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(removed["updated"]["notes"], 1)

            clear_req = Request(f"{base}/api/timer/clear-stopped", method="POST")
            with urlopen(clear_req, timeout=5) as resp:
                self.assertEqual(json.loads(resp.read().decode("utf-8"))["deleted"], 0)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_standup_weekdays_session_search_and_untagged_round_trip(self) -> None:
        self.assertEqual(
            self._run("task", "add", "Tagged API task", "--tags", "api")[0], 0
        )
        self.assertEqual(
            self._run(
                "task",
                "add",
                "Untagged blocker",
                "--priority",
                "high",
                "--due",
                "2026-12-10",
            )[0],
            0,
        )
        self.assertEqual(
            self._run(
                "timer",
                "log",
                "Architecture deep dive",
                "--minutes",
                "50",
                "--task-id",
                "1",
                "--date",
                "2026-12-18",
            )[0],
            0,
        )
        self.assertEqual(self._run("habit", "add", "Morning triage")[0], 0)
        self.assertEqual(
            self._run("habit", "check", "1", "--date", "2026-12-18")[0], 0
        )

        code, untagged_out = self._run("task", "list", "--untagged")
        self.assertEqual(code, 0)
        self.assertIn("Untagged blocker", untagged_out)
        self.assertNotIn("Tagged API task", untagged_out)

        code, show_out = self._run("timer", "show", "1")
        self.assertEqual(code, 0)
        self.assertIn("# Focus Session #1: Architecture deep dive", show_out)
        self.assertIn("Tagged API task", show_out)

        code, timer_search_out = self._run("timer", "list", "--search", "architecture")
        self.assertEqual(code, 0)
        self.assertIn("Architecture deep dive", timer_search_out)

        code, weekdays_json = self._run(
            "stats",
            "weekdays",
            "--days",
            "7",
            "--end-date",
            "2026-12-18",
            "--format",
            "json",
        )
        self.assertEqual(code, 0)
        weekday_items = {
            item["weekday"]: item for item in json.loads(weekdays_json)["items"]
        }
        self.assertEqual(weekday_items["Friday"]["focus_minutes"], 50)
        self.assertEqual(weekday_items["Friday"]["habit_checkins"], 1)

        code, standup_md = self._run("standup", "--date", "2026-12-18", "--format", "md")
        self.assertEqual(code, 0)
        self.assertIn("# Daily Standup (2026-12-18)", standup_md)
        self.assertIn("Untagged blocker", standup_md)
        self.assertIn("50m (1 sessions)", standup_md)

        storage = Storage(Config.from_env().db_path)
        server = create_server(storage, host="127.0.0.1", port=0, quiet=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_port}"
        try:
            with urlopen(f"{base}/api/tasks?untagged=true", timeout=5) as resp:
                untagged_tasks = json.loads(resp.read().decode("utf-8"))["tasks"]
                self.assertEqual([t["title"] for t in untagged_tasks], ["Untagged blocker"])

            with urlopen(f"{base}/api/timer?search=deep", timeout=5) as resp:
                sessions = json.loads(resp.read().decode("utf-8"))["sessions"]
                self.assertEqual([s["label"] for s in sessions], ["Architecture deep dive"])

            with urlopen(
                f"{base}/api/stats/weekdays?days=7&end_date=2026-12-18", timeout=5
            ) as resp:
                api_weekdays = {
                    item["weekday"]: item
                    for item in json.loads(resp.read().decode("utf-8"))["items"]
                }
                self.assertEqual(api_weekdays["Friday"]["focus_minutes"], 50)

            with urlopen(f"{base}/api/standup?date=2026-12-18", timeout=5) as resp:
                api_standup = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(api_standup["focus_minutes_today"], 50)
                self.assertIn("Untagged blocker", api_standup["markdown"])
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_period_comparison_task_date_range_vault_untagged_and_raw_snippet_round_trip(
        self,
    ) -> None:
        self.assertEqual(self._run("task", "add", "Early task", "--tags", "api")[0], 0)
        self.assertEqual(self._run("task", "add", "Recent task")[0], 0)
        storage = Storage(Config.from_env().db_path)
        with storage._connect() as conn:
            conn.execute(
                "UPDATE tasks SET created_at = '2026-12-01T09:00:00+00:00' WHERE id = 1"
            )

        self.assertEqual(
            self._run(
                "timer", "log", "Prev sprint", "--minutes", "20", "--date", "2026-12-10"
            )[0],
            0,
        )
        self.assertEqual(
            self._run(
                "timer", "log", "Curr sprint", "--minutes", "45", "--date", "2026-12-17"
            )[0],
            0,
        )
        self.assertEqual(
            self._run("note", "add", "Tagged note", "--tags", "arch")[0], 0
        )
        self.assertEqual(
            self._run("note", "add", "Untagged note", "--body", "Plain journal")[0], 0
        )
        self.assertEqual(
            self._run(
                "snippet",
                "add",
                "Tagged snip",
                "--lang",
                "python",
                "--code",
                "x = 1",
                "--tags",
                "py",
            )[0],
            0,
        )
        self.assertEqual(
            self._run(
                "snippet",
                "add",
                "Raw helper",
                "--lang",
                "python",
                "--code",
                "print(42)",
            )[0],
            0,
        )

        code, ranged_tasks = self._run(
            "task", "list", "--since", "2026-12-01", "--until", "2026-12-02"
        )
        self.assertEqual(code, 0)
        self.assertIn("Early task", ranged_tasks)
        self.assertNotIn("Recent task", ranged_tasks)

        code, untagged_notes = self._run("note", "list", "--untagged")
        self.assertEqual(code, 0)
        self.assertIn("Untagged note", untagged_notes)
        self.assertNotIn("Tagged note", untagged_notes)

        code, untagged_snips = self._run("snippet", "list", "--untagged")
        self.assertEqual(code, 0)
        self.assertIn("Raw helper", untagged_snips)
        self.assertNotIn("Tagged snip", untagged_snips)

        code, raw_snip = self._run("snippet", "get", "2", "--raw")
        self.assertEqual(code, 0)
        self.assertEqual(raw_snip.strip(), "print(42)")

        code, compare_json = self._run(
            "stats",
            "compare",
            "--days",
            "7",
            "--end-date",
            "2026-12-18",
            "--format",
            "json",
        )
        self.assertEqual(code, 0)
        compare_payload = json.loads(compare_json)
        metrics = {m["metric"]: m for m in compare_payload["metrics"]}
        self.assertEqual(metrics["focus_minutes"]["current"], 45)
        self.assertEqual(metrics["focus_minutes"]["previous"], 20)
        self.assertEqual(metrics["focus_minutes"]["delta"], 25)
        self.assertEqual(metrics["focus_minutes"]["change_pct"], 125.0)

        server = create_server(storage, host="127.0.0.1", port=0, quiet=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_port}"
        try:
            with urlopen(
                f"{base}/api/tasks?since=2026-12-01&until=2026-12-02", timeout=5
            ) as resp:
                api_tasks = json.loads(resp.read().decode("utf-8"))["tasks"]
                self.assertEqual([t["title"] for t in api_tasks], ["Early task"])

            with urlopen(f"{base}/api/notes?untagged=true", timeout=5) as resp:
                api_notes = json.loads(resp.read().decode("utf-8"))["notes"]
                self.assertEqual([n["title"] for n in api_notes], ["Untagged note"])

            with urlopen(f"{base}/api/snippets?untagged=true", timeout=5) as resp:
                api_snips = json.loads(resp.read().decode("utf-8"))["snippets"]
                self.assertEqual([s["title"] for s in api_snips], ["Raw helper"])

            with urlopen(
                f"{base}/api/stats/compare?days=7&end_date=2026-12-18", timeout=5
            ) as resp:
                api_compare = json.loads(resp.read().decode("utf-8"))
                api_metrics = {m["metric"]: m for m in api_compare["metrics"]}
                self.assertEqual(api_metrics["focus_minutes"]["delta"], 25)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_backlog_health_no_due_oldest_sort_cutoff_and_unlinked_round_trip(
        self,
    ) -> None:
        self.assertEqual(self._run("task", "add", "Stale unscheduled")[0], 0)
        self.assertEqual(
            self._run("task", "add", "Due soon work", "--due", "2026-12-22")[0], 0
        )
        self.assertEqual(self._run("task", "add", "Old done task")[0], 0)
        self.assertEqual(self._run("task", "add", "Recent done task")[0], 0)
        self.assertEqual(self._run("task", "done", "3")[0], 0)
        self.assertEqual(self._run("task", "done", "4")[0], 0)

        storage = Storage(Config.from_env().db_path)
        with storage._connect() as conn:
            conn.execute(
                "UPDATE tasks SET created_at = '2026-12-01T09:00:00+00:00' WHERE id = 1"
            )
            conn.execute(
                "UPDATE tasks SET created_at = '2026-12-18T09:00:00+00:00' WHERE id = 2"
            )
            conn.execute(
                "UPDATE tasks SET created_at = '2026-12-02T09:00:00+00:00', "
                "completed_at = '2026-12-05T09:00:00+00:00' WHERE id = 3"
            )
            conn.execute(
                "UPDATE tasks SET created_at = '2026-12-15T09:00:00+00:00', "
                "completed_at = '2026-12-16T09:00:00+00:00' WHERE id = 4"
            )

        self.assertEqual(
            self._run(
                "timer", "log", "Linked focus", "--minutes", "30", "--task-id", "2"
            )[0],
            0,
        )
        self.assertEqual(
            self._run("timer", "log", "Unlinked focus", "--minutes", "20")[0], 0
        )

        code, no_due_out = self._run(
            "task", "list", "--status", "todo", "--no-due", "--sort", "oldest"
        )
        self.assertEqual(code, 0)
        self.assertIn("Stale unscheduled", no_due_out)
        self.assertNotIn("Due soon work", no_due_out)

        code, unlinked_out = self._run("timer", "list", "--unlinked")
        self.assertEqual(code, 0)
        self.assertIn("Unlinked focus", unlinked_out)
        self.assertNotIn("Linked focus", unlinked_out)

        code, backlog_json = self._run(
            "stats",
            "backlog",
            "--stale-days",
            "14",
            "--as-of",
            "2026-12-20",
            "--format",
            "json",
        )
        self.assertEqual(code, 0)
        backlog_payload = json.loads(backlog_json)
        self.assertEqual(backlog_payload["open_tasks"], 2)
        self.assertEqual(backlog_payload["done_tasks"], 2)
        self.assertEqual(backlog_payload["stale_open_tasks"], 1)
        self.assertEqual(backlog_payload["no_due_tasks"], 1)
        self.assertEqual(backlog_payload["avg_completion_days"], 2.0)
        self.assertEqual(backlog_payload["oldest_open_task_id"], 1)

        server = create_server(storage, host="127.0.0.1", port=0, quiet=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_port}"
        try:
            with urlopen(
                f"{base}/api/stats/backlog?stale_days=14&as_of=2026-12-20", timeout=5
            ) as resp:
                api_backlog = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(api_backlog["oldest_open_days"], 19)
                self.assertEqual(api_backlog["due_soon_tasks"], 1)

            with urlopen(f"{base}/api/tasks?no_due=true&sort=oldest", timeout=5) as resp:
                no_due_tasks = json.loads(resp.read().decode("utf-8"))["tasks"]
                self.assertEqual([t["id"] for t in no_due_tasks], [1, 3, 4])

            with urlopen(f"{base}/api/timer?unlinked=true", timeout=5) as resp:
                unlinked_sessions = json.loads(resp.read().decode("utf-8"))["sessions"]
                self.assertEqual(
                    [s["label"] for s in unlinked_sessions], ["Unlinked focus"]
                )

            req = Request(
                f"{base}/api/tasks/clear-done",
                data=json.dumps({"before": "2026-12-10"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urlopen(req, timeout=5) as resp:
                cleared = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(cleared["deleted"], 1)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

        self.assertEqual(
            [t.id for t in storage.list_tasks(status="done")],
            [4],
        )

    def test_velocity_triage_session_sort_and_pending_habits_round_trip(self) -> None:
        from datetime import datetime, timezone

        today_str = datetime.now(timezone.utc).date().isoformat()
        self.assertEqual(
            self._run("task", "add", "Stale task")[0],
            0,
        )
        self.assertEqual(
            self._run("task", "add", "Due today task", "--due", today_str)[0],
            0,
        )
        self.assertEqual(
            self._run("task", "add", "Completed task")[0],
            0,
        )
        self.assertEqual(self._run("task", "done", "3")[0], 0)

        storage = Storage(Config.from_env().db_path)
        with storage._connect() as conn:
            conn.execute(
                "UPDATE tasks SET created_at = '2026-12-01T09:00:00+00:00' WHERE id = 1"
            )
            conn.execute(
                "UPDATE tasks SET created_at = '2026-12-10T09:00:00+00:00', "
                "completed_at = '2026-12-12T09:00:00+00:00' WHERE id = 3"
            )

        self.assertEqual(
            self._run("timer", "log", "Short sprint", "--minutes", "15", "--date", "2026-12-12")[0],
            0,
        )
        self.assertEqual(
            self._run("timer", "log", "Long sprint", "--minutes", "45", "--date", "2026-12-18")[0],
            0,
        )
        self.assertEqual(self._run("habit", "add", "Checked habit")[0], 0)
        self.assertEqual(self._run("habit", "add", "Pending habit")[0], 0)
        self.assertEqual(self._run("habit", "check", "1", "--date", "2026-12-20")[0], 0)

        code, due_today_out = self._run("task", "list", "--due-today")
        self.assertEqual(code, 0)
        self.assertIn("Due today task", due_today_out)
        self.assertNotIn("Stale task", due_today_out)

        code, sorted_timer = self._run("timer", "list", "--sort", "longest")
        self.assertEqual(code, 0)
        self.assertLess(sorted_timer.index("Long sprint"), sorted_timer.index("Short sprint"))

        code, pending_cli = self._run("habit", "list", "--pending", "--as-of", "2026-12-20")
        self.assertEqual(code, 0)
        self.assertIn("Pending habit", pending_cli)
        self.assertNotIn("Checked habit", pending_cli)

        code, vel_json = self._run(
            "stats",
            "velocity",
            "--weeks",
            "2",
            "--end-date",
            "2026-12-18",
            "--format",
            "json",
        )
        self.assertEqual(code, 0)
        vel_payload = json.loads(vel_json)
        self.assertEqual(vel_payload["total_tasks_completed"], 1)
        self.assertEqual(vel_payload["total_focus_minutes"], 60)

        server = create_server(storage, host="127.0.0.1", port=0, quiet=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_port}"
        try:
            with urlopen(f"{base}/api/tasks?due_today=true", timeout=5) as resp:
                due_tasks = json.loads(resp.read().decode("utf-8"))["tasks"]
                self.assertEqual([t["title"] for t in due_tasks], ["Due today task"])

            with urlopen(
                f"{base}/api/tasks?stale_days=14&as_of=2026-12-20", timeout=5
            ) as resp:
                stale_tasks = json.loads(resp.read().decode("utf-8"))["tasks"]
                self.assertEqual([t["title"] for t in stale_tasks], ["Stale task"])

            with urlopen(f"{base}/api/timer?sort=longest", timeout=5) as resp:
                sessions = json.loads(resp.read().decode("utf-8"))["sessions"]
                self.assertEqual([s["duration_minutes"] for s in sessions], [45, 15])

            with urlopen(f"{base}/api/habits?pending=true&as_of=2026-12-20", timeout=5) as resp:
                pending_habits = json.loads(resp.read().decode("utf-8"))["habits"]
                self.assertEqual([h["name"] for h in pending_habits], ["Pending habit"])

            with urlopen(
                f"{base}/api/stats/velocity?weeks=2&end_date=2026-12-18", timeout=5
            ) as resp:
                api_vel = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(api_vel["avg_focus_minutes_per_week"], 30.0)
                self.assertIsNone(api_vel["weeks"][0]["avg_lead_days"])
                self.assertEqual(api_vel["weeks"][1]["avg_lead_days"], 2.0)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_focus_distribution_habit_check_all_vault_sort_and_query_filters_round_trip(
        self,
    ) -> None:
        self.assertEqual(self._run("task", "add", "Alpha done")[0], 0)
        self.assertEqual(self._run("task", "add", "Beta done")[0], 0)
        self.assertEqual(self._run("task", "done", "1")[0], 0)
        self.assertEqual(self._run("task", "done", "2")[0], 0)

        storage = Storage(Config.from_env().db_path)
        with storage._connect() as conn:
            conn.execute(
                "UPDATE tasks SET completed_at = '2026-12-05T10:00:00+00:00' WHERE id = 1"
            )
            conn.execute(
                "UPDATE tasks SET completed_at = '2026-12-20T10:00:00+00:00' WHERE id = 2"
            )

        self.assertEqual(
            self._run("timer", "log", "Quick check", "--minutes", "10", "--date", "2026-12-20")[0],
            0,
        )
        self.assertEqual(
            self._run("timer", "log", "Standard block", "--minutes", "25", "--date", "2026-12-20")[0],
            0,
        )
        self.assertEqual(
            self._run("timer", "log", "Deep work", "--minutes", "60", "--date", "2026-12-20")[0],
            0,
        )
        self.assertEqual(self._run("note", "add", "Zebra memo")[0], 0)
        self.assertEqual(self._run("note", "add", "Alpha memo")[0], 0)
        self.assertEqual(
            self._run("snippet", "add", "Zebra snip", "--lang", "python", "--code", "z = 1")[0],
            0,
        )
        self.assertEqual(
            self._run("snippet", "add", "Alpha snip", "--lang", "bash", "--code", "echo a")[0],
            0,
        )
        self.assertEqual(self._run("habit", "add", "Daily review", "--target", "5")[0], 0)
        self.assertEqual(self._run("habit", "add", "Daily tests", "--target", "5")[0], 0)

        code, comp_out = self._run(
            "task",
            "list",
            "--completed-since",
            "2026-12-10",
            "--completed-until",
            "2026-12-25",
            "--sort",
            "completed",
        )
        self.assertEqual(code, 0)
        self.assertIn("Beta done", comp_out)
        self.assertNotIn("Alpha done", comp_out)

        code, min_out = self._run("timer", "list", "--min-minutes", "25")
        self.assertEqual(code, 0)
        self.assertIn("Deep work", min_out)
        self.assertIn("Standard block", min_out)
        self.assertNotIn("Quick check", min_out)

        code, note_out = self._run("note", "list", "--sort", "title")
        self.assertEqual(code, 0)
        self.assertLess(note_out.index("Alpha memo"), note_out.index("Zebra memo"))

        code, snip_out = self._run("snippet", "list", "--sort", "language")
        self.assertEqual(code, 0)
        self.assertLess(snip_out.index("Alpha snip"), snip_out.index("Zebra snip"))

        code, check_all_out = self._run("habit", "check-all", "--date", "2026-12-19")
        self.assertEqual(code, 0)
        self.assertIn("Checked in 2 habits for 2026-12-19.", check_all_out)

        code, habit_show_out = self._run("habit", "show", "1", "--as-of", "2026-12-19")
        self.assertEqual(code, 0)
        self.assertIn("# Habit #1: Daily review", habit_show_out)
        self.assertIn("Last checked: 2026-12-19", habit_show_out)

        code, dist_json = self._run(
            "stats",
            "focus",
            "--distribution",
            "--days",
            "7",
            "--end-date",
            "2026-12-20",
            "--format",
            "json",
        )
        self.assertEqual(code, 0)
        dist_items = {item["bucket"]: item for item in json.loads(dist_json)["items"]}
        self.assertEqual(dist_items["quick"]["minutes"], 10)
        self.assertEqual(dist_items["standard"]["sessions"], 1)
        self.assertEqual(dist_items["deep"]["minutes"], 60)

        server = create_server(storage, host="127.0.0.1", port=0, quiet=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_port}"
        try:
            with urlopen(
                f"{base}/api/tasks?completed_since=2026-12-10&sort=completed", timeout=5
            ) as resp:
                comp_tasks = json.loads(resp.read().decode("utf-8"))["tasks"]
                self.assertEqual([t["title"] for t in comp_tasks], ["Beta done"])

            with urlopen(f"{base}/api/timer?min_minutes=30", timeout=5) as resp:
                deep_sessions = json.loads(resp.read().decode("utf-8"))["sessions"]
                self.assertEqual([s["label"] for s in deep_sessions], ["Deep work"])

            with urlopen(f"{base}/api/notes?sort=title", timeout=5) as resp:
                sorted_notes = json.loads(resp.read().decode("utf-8"))["notes"]
                self.assertEqual(
                    [n["title"] for n in sorted_notes], ["Alpha memo", "Zebra memo"]
                )

            with urlopen(f"{base}/api/snippets?sort=language", timeout=5) as resp:
                sorted_snips = json.loads(resp.read().decode("utf-8"))["snippets"]
                self.assertEqual(
                    [s["title"] for s in sorted_snips], ["Alpha snip", "Zebra snip"]
                )

            with urlopen(
                f"{base}/api/stats/focus-distribution?days=7&end_date=2026-12-20",
                timeout=5,
            ) as resp:
                api_dist = {
                    item["bucket"]: item
                    for item in json.loads(resp.read().decode("utf-8"))["items"]
                }
                self.assertEqual(api_dist["deep"]["sessions"], 1)
                self.assertEqual(api_dist["deep"]["minutes"], 60)

            check_req = Request(
                f"{base}/api/habits/check-all",
                data=json.dumps({"date": "2026-12-20"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urlopen(check_req, timeout=5) as resp:
                check_res = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(check_res["checked"], 2)
                self.assertEqual(check_res["date"], "2026-12-20")
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_vault_stats_habit_uncheck_all_search_sort_and_max_minutes_round_trip(
        self,
    ) -> None:
        self.assertEqual(self._run("task", "add", "Zebra task")[0], 0)
        self.assertEqual(self._run("task", "add", "Alpha task")[0], 0)
        self.assertEqual(
            self._run("timer", "log", "Quick check", "--minutes", "10", "--date", "2026-12-20")[0],
            0,
        )
        self.assertEqual(
            self._run("timer", "log", "Deep work", "--minutes", "60", "--date", "2026-12-20")[0],
            0,
        )
        self.assertEqual(self._run("note", "add", "Arch note", "--tags", "arch")[0], 0)
        self.assertEqual(
            self._run(
                "snippet",
                "add",
                "JSON helper",
                "--lang",
                "python",
                "--code",
                "json.loads(x)",
                "--tags",
                "json",
            )[0],
            0,
        )
        self.assertEqual(self._run("snippet", "add", "Shell helper", "--lang", "bash", "--code", "echo hi")[0], 0)
        self.assertEqual(self._run("habit", "add", "Zeta habit", "--target", "4")[0], 0)
        self.assertEqual(self._run("habit", "add", "Alpha habit", "--target", "7")[0], 0)
        self.assertEqual(self._run("habit", "check-all", "--date", "2026-12-20")[0], 0)

        code, title_tasks = self._run("task", "list", "--sort", "title")
        self.assertEqual(code, 0)
        self.assertLess(title_tasks.index("Alpha task"), title_tasks.index("Zebra task"))

        code, max_timer = self._run("timer", "list", "--max-minutes", "20")
        self.assertEqual(code, 0)
        self.assertIn("Quick check", max_timer)
        self.assertNotIn("Deep work", max_timer)

        code, habit_list = self._run("habit", "list", "--search", "alpha", "--sort", "name")
        self.assertEqual(code, 0)
        self.assertIn("Alpha habit", habit_list)
        self.assertNotIn("Zeta habit", habit_list)

        code, vault_json = self._run("stats", "vault", "--days", "30", "--format", "json")
        self.assertEqual(code, 0)
        vault_payload = json.loads(vault_json)
        self.assertEqual(vault_payload["total_items"], 3)
        self.assertEqual(vault_payload["untagged_snippets"], 1)
        self.assertEqual(vault_payload["distinct_languages"], 2)

        storage = Storage(Config.from_env().db_path)
        server = create_server(storage, host="127.0.0.1", port=0, quiet=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_port}"
        try:
            with urlopen(f"{base}/api/tasks?sort=title", timeout=5) as resp:
                api_tasks = json.loads(resp.read().decode("utf-8"))["tasks"]
                self.assertEqual([t["title"] for t in api_tasks], ["Alpha task", "Zebra task"])

            with urlopen(f"{base}/api/timer?max_minutes=20", timeout=5) as resp:
                api_sessions = json.loads(resp.read().decode("utf-8"))["sessions"]
                self.assertEqual([s["label"] for s in api_sessions], ["Quick check"])

            with urlopen(f"{base}/api/habits?search=habit&sort=name", timeout=5) as resp:
                api_habits = json.loads(resp.read().decode("utf-8"))["habits"]
                self.assertEqual([h["name"] for h in api_habits], ["Alpha habit", "Zeta habit"])

            with urlopen(f"{base}/api/stats/vault?days=30", timeout=5) as resp:
                api_vault = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(api_vault["total_notes"], 1)
                self.assertEqual(api_vault["total_snippets"], 2)

            uncheck_req = Request(
                f"{base}/api/habits/uncheck-all",
                data=json.dumps({"date": "2026-12-20"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urlopen(uncheck_req, timeout=5) as resp:
                uncheck_res = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(uncheck_res["removed"], 2)
                self.assertEqual(uncheck_res["date"], "2026-12-20")
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

        code, pending_after = self._run("habit", "list", "--pending", "--as-of", "2026-12-20")
        self.assertEqual(code, 0)
        self.assertIn("Alpha habit", pending_after)
        self.assertIn("Zeta habit", pending_after)


if __name__ == "__main__":
    unittest.main()
