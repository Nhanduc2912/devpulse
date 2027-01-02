"""Unit tests for the DevPulse local HTTP server and REST API."""

from __future__ import annotations

import json
import tempfile
import threading
import unittest
from pathlib import Path
from typing import Any
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from devpulse import __version__
from devpulse.server import create_server
from devpulse.storage import Storage


class ServerApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp_dir.name) / "server.db"
        self.storage = Storage(self.db_path)
        self.server = create_server(self.storage, host="127.0.0.1", port=0, quiet=True)
        self.port = self.server.server_port
        self.base_url = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.tmp_dir.cleanup()

    def _request_json(
        self,
        path: str,
        *,
        method: str = "GET",
        body: dict[str, Any] | None = None,
    ) -> tuple[int, Any]:
        data = None
        headers: dict[str, str] = {}
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = Request(f"{self.base_url}{path}", data=data, headers=headers, method=method)
        try:
            with urlopen(req, timeout=5) as resp:
                raw = resp.read().decode("utf-8")
                return resp.status, json.loads(raw)
        except HTTPError as err:
            raw = err.read().decode("utf-8")
            return err.code, json.loads(raw)

    def test_health_and_unknown_endpoint(self) -> None:
        status, payload = self._request_json("/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["version"], __version__)

        status, err_payload = self._request_json("/api/does-not-exist")
        self.assertEqual(status, 404)
        self.assertIn("error", err_payload)

    def test_summary_and_stats_endpoints(self) -> None:
        t = self.storage.add_task("API design", priority="high")
        self.storage.complete_task(t.id)
        self.storage.log_session("Server work", duration_minutes=30, task_id=t.id)
        self.storage.add_habit("Code daily")

        status, summary = self._request_json("/api/summary")
        self.assertEqual(status, 200)
        self.assertEqual(summary["counts"]["tasks_done"], 1)
        self.assertEqual(summary["counts"]["tasks_overdue"], 0)
        self.assertEqual(summary["counts"]["habits"], 1)

        status, daily = self._request_json("/api/stats/daily")
        self.assertEqual(status, 200)
        self.assertEqual(daily["focus_minutes"], 30)

        status, weekly = self._request_json("/api/stats/weekly")
        self.assertEqual(status, 200)
        self.assertEqual(len(weekly["days"]), 7)

        status, trends = self._request_json("/api/stats/trends?days=10")
        self.assertEqual(status, 200)
        self.assertEqual(trends["window_days"], 10)
        self.assertEqual(len(trends["days"]), 10)

        status, bad = self._request_json("/api/stats/trends?days=abc")
        self.assertEqual(status, 400)
        self.assertIn("error", bad)

        status, compare = self._request_json("/api/stats/compare?days=7")
        self.assertEqual(status, 200)
        self.assertEqual(compare["window_days"], 7)
        compare_map = {m["metric"]: m for m in compare["metrics"]}
        self.assertEqual(compare_map["tasks_completed"]["current"], 1)
        self.assertEqual(compare_map["focus_minutes"]["current"], 30)

        status, bad_compare = self._request_json("/api/stats/compare?days=0")
        self.assertEqual(status, 400)

        status, focus_by_task = self._request_json("/api/stats/focus-by-task?days=7")
        self.assertEqual(status, 200)
        self.assertEqual(len(focus_by_task["items"]), 1)
        self.assertEqual(focus_by_task["items"][0]["title"], "API design")
        self.assertEqual(focus_by_task["items"][0]["minutes"], 30)

        status, bad_focus = self._request_json("/api/stats/focus-by-task?days=0")
        self.assertEqual(status, 400)

        status, focus_by_tag = self._request_json("/api/stats/focus-by-tag?days=7")
        self.assertEqual(status, 200)
        self.assertEqual(focus_by_tag["items"][0]["tag"], "untagged")
        self.assertEqual(focus_by_tag["items"][0]["minutes"], 30)

        status, bad_tag_focus = self._request_json("/api/stats/focus-by-tag?days=0")
        self.assertEqual(status, 400)

        status, priorities = self._request_json("/api/stats/priorities")
        self.assertEqual(status, 200)
        self.assertEqual(len(priorities["items"]), 3)
        self.assertEqual(priorities["items"][0]["priority"], "high")
        self.assertEqual(priorities["items"][0]["done"], 1)

        status, bad_prio = self._request_json("/api/stats/priorities?as_of=bad-date")
        self.assertEqual(status, 400)
        self.assertIn("active_day_streak", summary)

        status, habit_stats = self._request_json("/api/stats/habits")
        self.assertEqual(status, 200)
        self.assertEqual(len(habit_stats["items"]), 1)
        self.assertEqual(habit_stats["items"][0]["name"], "Code daily")
        self.assertFalse(habit_stats["items"][0]["on_track"])

        status, bad_habit_stats = self._request_json("/api/stats/habits?as_of=bad")
        self.assertEqual(status, 400)

        t_tagged = self.storage.add_task("Tagged task", tags="api,core")
        self.storage.log_session("Tagged sprint", duration_minutes=15, task_id=t_tagged.id)
        status, tag_stats = self._request_json("/api/stats/tags?days=7")
        self.assertEqual(status, 200)
        self.assertEqual(tag_stats["items"][0]["tag"], "api")
        self.assertEqual(tag_stats["items"][0]["focus_minutes"], 15)

        status, bad_tag_stats = self._request_json("/api/stats/tags?days=0")
        self.assertEqual(status, 400)

        status, focus_overview = self._request_json("/api/stats/focus-overview?days=7")
        self.assertEqual(status, 200)
        self.assertEqual(focus_overview["completed_sessions"], 2)
        self.assertEqual(focus_overview["total_minutes"], 45)
        self.assertEqual(focus_overview["linked_minutes"], 45)

        status, bad_overview = self._request_json("/api/stats/focus-overview?days=0")
        self.assertEqual(status, 400)

        status, activity = self._request_json("/api/stats/activity?days=7")
        self.assertEqual(status, 200)
        self.assertEqual(activity["window_days"], 7)
        self.assertEqual(len(activity["items"]), 7)
        self.assertGreaterEqual(activity["items"][-1]["total_events"], 3)

        status, bad_activity = self._request_json("/api/stats/activity?days=0")
        self.assertEqual(status, 400)

        status, weekdays = self._request_json("/api/stats/weekdays?days=7")
        self.assertEqual(status, 200)
        self.assertEqual(weekdays["window_days"], 7)
        self.assertEqual(len(weekdays["items"]), 7)
        self.assertEqual(sum(d["focus_minutes"] for d in weekdays["items"]), 45)

        status, bad_weekdays = self._request_json("/api/stats/weekdays?days=0")
        self.assertEqual(status, 400)

        status, standup = self._request_json("/api/standup")
        self.assertEqual(status, 200)
        self.assertEqual(standup["focus_minutes_today"], 45)
        self.assertIn("# Daily Standup", standup["markdown"])

        status, bad_standup = self._request_json("/api/standup?date=bad-date")
        self.assertEqual(status, 400)

        status, backlog = self._request_json("/api/stats/backlog?stale_days=7")
        self.assertEqual(status, 200)
        self.assertEqual(backlog["stale_days"], 7)
        self.assertEqual(backlog["done_tasks"], 1)
        self.assertEqual(backlog["open_tasks"], 1)

        status, bad_backlog = self._request_json("/api/stats/backlog?stale_days=0")
        self.assertEqual(status, 400)

        status, velocity = self._request_json("/api/stats/velocity?weeks=2")
        self.assertEqual(status, 200)
        self.assertEqual(velocity["window_weeks"], 2)
        self.assertEqual(len(velocity["weeks"]), 2)
        self.assertEqual(velocity["total_focus_minutes"], 45)

        status, bad_velocity = self._request_json("/api/stats/velocity?weeks=0")
        self.assertEqual(status, 400)

    def test_task_crud_and_filtering_endpoints(self) -> None:
        status, created = self._request_json(
            "/api/tasks",
            method="POST",
            body={
                "title": "Build REST API",
                "priority": "high",
                "tags": ["api", "python"],
                "due_date": "2026-12-30",
            },
        )
        self.assertEqual(status, 201)
        task_id = created["task"]["id"]
        self.assertEqual(created["task"]["priority"], "high")
        self.assertEqual(created["task"]["tags"], ["api", "python"])

        self._request_json(
            "/api/tasks",
            method="POST",
            body={"title": "Low priority cleanup", "priority": "low"},
        )

        status, filtered = self._request_json("/api/tasks?tag=api&sort=priority")
        self.assertEqual(status, 200)
        self.assertEqual(len(filtered["tasks"]), 1)
        self.assertEqual(filtered["tasks"][0]["id"], task_id)

        status, by_prio = self._request_json("/api/tasks?priority=high")
        self.assertEqual(status, 200)
        self.assertEqual([t["id"] for t in by_prio["tasks"]], [task_id])

        status, untagged = self._request_json("/api/tasks?untagged=true")
        self.assertEqual(status, 200)
        self.assertEqual([t["title"] for t in untagged["tasks"]], ["Low priority cleanup"])

        status, no_due = self._request_json("/api/tasks?no_due=true&sort=oldest")
        self.assertEqual(status, 200)
        self.assertEqual([t["title"] for t in no_due["tasks"]], ["Low priority cleanup"])

        status, conflict_no_due = self._request_json("/api/tasks?no_due=true&overdue=true")
        self.assertEqual(status, 400)

        status, conflict_tag = self._request_json("/api/tasks?tag=api&untagged=true")
        self.assertEqual(status, 400)

        status, ranged_tasks = self._request_json(
            "/api/tasks?since=2020-01-01&until=2099-12-31"
        )
        self.assertEqual(status, 200)
        self.assertEqual(len(ranged_tasks["tasks"]), 2)

        status, bad_task_range = self._request_json(
            "/api/tasks?since=2026-12-30&until=2026-12-01"
        )
        self.assertEqual(status, 400)

        status, bad_prio = self._request_json("/api/tasks?priority=urgent")
        self.assertEqual(status, 400)

        status, overdue = self._request_json("/api/tasks?overdue=true&as_of=2026-12-31")
        self.assertEqual(status, 200)
        self.assertEqual([t["id"] for t in overdue["tasks"]], [task_id])

        status, due_soon = self._request_json(
            "/api/tasks?due_within=5&as_of=2026-12-26"
        )
        self.assertEqual(status, 200)
        self.assertEqual([t["id"] for t in due_soon["tasks"]], [task_id])

        status, due_today = self._request_json(
            "/api/tasks?due_today=true&as_of=2026-12-30"
        )
        self.assertEqual(status, 200)
        self.assertEqual([t["id"] for t in due_today["tasks"]], [task_id])

        status, stale_empty = self._request_json(
            "/api/tasks?stale_days=14&as_of=2026-12-30"
        )
        self.assertEqual(status, 200)
        self.assertEqual(stale_empty["tasks"], [])

        status, bad_stale = self._request_json("/api/tasks?stale_days=0")
        self.assertEqual(status, 400)

        status, conflict_due_today = self._request_json(
            "/api/tasks?due_today=true&overdue=true"
        )
        self.assertEqual(status, 400)

        status, bad_due_within = self._request_json("/api/tasks?due_within=-1")
        self.assertEqual(status, 400)

        status, conflict_filter = self._request_json(
            "/api/tasks?overdue=true&due_within=3"
        )
        self.assertEqual(status, 400)

        status, bad_overdue = self._request_json("/api/tasks?overdue=maybe")
        self.assertEqual(status, 400)
        self.assertIn("error", bad_overdue)

        status, fetched = self._request_json(f"/api/tasks/{task_id}")
        self.assertEqual(status, 200)
        self.assertEqual(fetched["task"]["title"], "Build REST API")

        status, done_res = self._request_json(f"/api/tasks/{task_id}/done", method="POST")
        self.assertEqual(status, 200)
        self.assertEqual(done_res["task"]["status"], "done")

        status, reopen_res = self._request_json(f"/api/tasks/{task_id}/reopen", method="POST")
        self.assertEqual(status, 200)
        self.assertEqual(reopen_res["task"]["status"], "todo")
        self.assertIsNone(reopen_res["task"]["completed_at"])

        status, missing_reopen = self._request_json("/api/tasks/9999/reopen", method="POST")
        self.assertEqual(status, 404)

        status, patched = self._request_json(
            f"/api/tasks/{task_id}",
            method="PATCH",
            body={"title": "Updated REST API", "priority": "medium", "due_date": None},
        )
        self.assertEqual(status, 200)
        self.assertEqual(patched["task"]["title"], "Updated REST API")
        self.assertEqual(patched["task"]["priority"], "medium")
        self.assertIsNone(patched["task"]["due_date"])

        status, empty_patch = self._request_json(
            f"/api/tasks/{task_id}", method="PATCH", body={}
        )
        self.assertEqual(status, 400)

        status, missing_patch = self._request_json(
            "/api/tasks/9999", method="PATCH", body={"title": "Ghost"}
        )
        self.assertEqual(status, 404)

        status, del_res = self._request_json(f"/api/tasks/{task_id}", method="DELETE")
        self.assertEqual(status, 200)
        self.assertTrue(del_res["deleted"])

        status, missing = self._request_json(f"/api/tasks/{task_id}")
        self.assertEqual(status, 404)

        status, bad_post = self._request_json("/api/tasks", method="POST", body={"title": ""})
        self.assertEqual(status, 400)
        self.assertIn("error", bad_post)

        # Clear completed tasks endpoint
        self.storage.add_task("Keep open")
        done_t = self.storage.add_task("Clear me")
        self.storage.complete_task(done_t.id)
        status, cleared = self._request_json("/api/tasks/clear-done", method="POST")
        self.assertEqual(status, 200)
        self.assertEqual(cleared["deleted"], 1)

        done_t2 = self.storage.add_task("Cutoff done")
        self.storage.complete_task(done_t2.id)
        status, kept = self._request_json(
            "/api/tasks/clear-done", method="POST", body={"before": "2000-01-01"}
        )
        self.assertEqual(status, 200)
        self.assertEqual(kept["deleted"], 0)
        status, bad_cutoff = self._request_json(
            "/api/tasks/clear-done", method="POST", body={"before": "bad-date"}
        )
        self.assertEqual(status, 400)
        self.storage.delete_task(done_t2.id)
        self.assertEqual(
            [t.title for t in self.storage.list_tasks()],
            ["Keep open", "Low priority cleanup"],
        )

    def test_timer_habits_notes_and_snippets_endpoints(self) -> None:
        # Timer lifecycle
        status, timer_state = self._request_json("/api/timer")
        self.assertEqual(status, 200)
        self.assertIsNone(timer_state["active"])

        status, started = self._request_json(
            "/api/timer/start",
            method="POST",
            body={"label": "Deep focus", "minutes": 25},
        )
        self.assertEqual(status, 201)
        self.assertEqual(started["session"]["status"], "running")

        status, stopped = self._request_json(
            "/api/timer/stop",
            method="POST",
            body={"completed": True, "minutes": 20},
        )
        self.assertEqual(status, 200)
        self.assertEqual(stopped["session"]["status"], "completed")
        self.assertEqual(stopped["session"]["duration_minutes"], 20)

        status, logged = self._request_json(
            "/api/timer/log",
            method="POST",
            body={"label": "Quick review", "minutes": 10},
        )
        self.assertEqual(status, 201)
        self.assertEqual(logged["session"]["duration_minutes"], 10)

        linked_task = self.storage.add_task("Linked timer task")
        linked_sprint = self.storage.log_session(
            "Linked sprint", duration_minutes=15, task_id=linked_task.id
        )
        status, unlinked_timer = self._request_json("/api/timer?unlinked=true")
        self.assertEqual(status, 200)
        self.assertTrue(all(s["task_id"] is None for s in unlinked_timer["sessions"]))
        self.assertEqual(len(unlinked_timer["sessions"]), 2)
        status, conflict_timer = self._request_json(
            f"/api/timer?task_id={linked_task.id}&unlinked=true"
        )
        self.assertEqual(status, 400)
        self.storage.delete_session(linked_sprint.id)
        self.storage.delete_task(linked_task.id)

        status, stop_none = self._request_json("/api/timer/stop", method="POST", body={})
        self.assertEqual(status, 404)

        status, filtered_timer = self._request_json("/api/timer?status=completed")
        self.assertEqual(status, 200)
        self.assertEqual(len(filtered_timer["sessions"]), 2)

        status, sorted_timer = self._request_json("/api/timer?status=completed&sort=longest")
        self.assertEqual(status, 200)
        self.assertEqual(
            [s["duration_minutes"] for s in sorted_timer["sessions"]],
            [20, 10],
        )

        status, bad_sort = self._request_json("/api/timer?sort=shortest")
        self.assertEqual(status, 400)

        status, searched_timer = self._request_json("/api/timer?search=quick")
        self.assertEqual(status, 200)
        self.assertEqual([s["label"] for s in searched_timer["sessions"]], ["Quick review"])

        status, bad_timer = self._request_json("/api/timer?status=invalid")
        self.assertEqual(status, 400)

        status, bad_timer_range = self._request_json(
            "/api/timer?since=2026-12-25&until=2026-12-01"
        )
        self.assertEqual(status, 400)

        logged_id = logged["session"]["id"]
        status, single_timer = self._request_json(f"/api/timer/{logged_id}")
        self.assertEqual(status, 200)
        self.assertEqual(single_timer["session"]["label"], "Quick review")

        status, patched_timer = self._request_json(
            f"/api/timer/{logged_id}",
            method="PATCH",
            body={"label": "Deep code review", "minutes": 35, "task_id": None},
        )
        self.assertEqual(status, 200)
        self.assertEqual(patched_timer["session"]["label"], "Deep code review")
        self.assertEqual(patched_timer["session"]["duration_minutes"], 35)
        self.assertIsNone(patched_timer["session"]["task_id"])

        status, bad_timer_patch = self._request_json(
            f"/api/timer/{logged_id}",
            method="PATCH",
            body={"task_id": "abc"},
        )
        self.assertEqual(status, 400)

        status, missing_timer_patch = self._request_json(
            "/api/timer/9999",
            method="PATCH",
            body={"label": "Missing"},
        )
        self.assertEqual(status, 404)

        status, del_timer = self._request_json(
            f"/api/timer/{logged_id}", method="DELETE"
        )
        self.assertEqual(status, 200)
        self.assertTrue(del_timer["deleted"])

        status, missing_timer = self._request_json(f"/api/timer/{logged_id}")
        self.assertEqual(status, 404)

        status, del_missing = self._request_json(
            f"/api/timer/{logged_id}", method="DELETE"
        )
        self.assertEqual(status, 404)

        status, dated_log = self._request_json(
            "/api/timer/log",
            method="POST",
            body={"label": "Backdated sprint", "minutes": 15, "date": "2026-12-12"},
        )
        self.assertEqual(status, 201)
        self.assertTrue(dated_log["session"]["started_at"].startswith("2026-12-12"))

        status, bad_dated_log = self._request_json(
            "/api/timer/log",
            method="POST",
            body={"label": "Bad date", "minutes": 15, "date": 123},
        )
        self.assertEqual(status, 400)

        self.storage.start_timer("Aborted sprint", duration_minutes=10)
        self.storage.stop_timer(completed=False)
        status, cleared_stopped = self._request_json(
            "/api/timer/clear-stopped", method="POST"
        )
        self.assertEqual(status, 200)
        self.assertEqual(cleared_stopped["deleted"], 1)

        # Habits
        status, habit = self._request_json(
            "/api/habits",
            method="POST",
            body={"name": "Read docs", "target_per_week": 5},
        )
        self.assertEqual(status, 201)
        habit_id = habit["habit"]["id"]

        status, checked = self._request_json(
            f"/api/habits/{habit_id}/check",
            method="POST",
            body={"date": "2026-12-19"},
        )
        self.assertEqual(status, 200)
        self.assertTrue(checked["recorded"])
        self.assertEqual(checked["current_streak"], 1)

        status, habits_list = self._request_json("/api/habits?as_of=2026-12-19")
        self.assertEqual(status, 200)
        self.assertEqual(habits_list["habits"][0]["current_streak"], 1)
        self.assertEqual(habits_list["habits"][0]["weekly_checkins"], 1)

        status, pending_same_day = self._request_json(
            "/api/habits?as_of=2026-12-19&pending=true"
        )
        self.assertEqual(status, 200)
        self.assertEqual(pending_same_day["habits"], [])

        status, pending_next_day = self._request_json(
            "/api/habits?as_of=2026-12-20&pending=true"
        )
        self.assertEqual(status, 200)
        self.assertEqual(len(pending_next_day["habits"]), 1)

        status, single_habit = self._request_json(
            f"/api/habits/{habit_id}?as_of=2026-12-19"
        )
        self.assertEqual(status, 200)
        self.assertEqual(single_habit["habit"]["name"], "Read docs")
        self.assertEqual(single_habit["habit"]["current_streak"], 1)

        status, missing_habit = self._request_json("/api/habits/9999")
        self.assertEqual(status, 404)

        status, habit_logs = self._request_json(f"/api/habits/{habit_id}/logs?limit=5")
        self.assertEqual(status, 200)
        self.assertEqual(len(habit_logs["logs"]), 1)
        self.assertEqual(habit_logs["logs"][0]["logged_date"], "2026-12-19")

        status, bad_logs_limit = self._request_json(f"/api/habits/{habit_id}/logs?limit=0")
        self.assertEqual(status, 400)

        status, ranged_logs = self._request_json(
            f"/api/habits/{habit_id}/logs?since=2026-12-19&until=2026-12-19"
        )
        self.assertEqual(status, 200)
        self.assertEqual(len(ranged_logs["logs"]), 1)

        status, bad_logs_range = self._request_json(
            f"/api/habits/{habit_id}/logs?since=2026-12-20&until=2026-12-10"
        )
        self.assertEqual(status, 400)

        status, missing_logs = self._request_json("/api/habits/9999/logs")
        self.assertEqual(status, 404)

        status, unchecked = self._request_json(
            f"/api/habits/{habit_id}/uncheck",
            method="POST",
            body={"date": "2026-12-19"},
        )
        self.assertEqual(status, 200)
        self.assertTrue(unchecked["removed"])
        self.assertEqual(unchecked["current_streak"], 0)
        self.assertEqual(unchecked["weekly_checkins"], 0)

        status, patched_habit = self._request_json(
            f"/api/habits/{habit_id}",
            method="PATCH",
            body={"name": "Read tech docs", "target_per_week": 6},
        )
        self.assertEqual(status, 200)
        self.assertEqual(patched_habit["habit"]["name"], "Read tech docs")
        self.assertEqual(patched_habit["habit"]["target_per_week"], 6)

        status, bad_habit_patch = self._request_json(
            f"/api/habits/{habit_id}",
            method="PATCH",
            body={"target_per_week": "five"},
        )
        self.assertEqual(status, 400)

        status, del_habit = self._request_json(f"/api/habits/{habit_id}", method="DELETE")
        self.assertEqual(status, 200)
        self.assertTrue(del_habit["deleted"])

        # Notes & Snippets
        status, note = self._request_json(
            "/api/notes",
            method="POST",
            body={"title": "Design", "body": "REST API clean", "tags": ["arch"]},
        )
        self.assertEqual(status, 201)
        note_id = note["note"]["id"]

        status, notes_list = self._request_json("/api/notes?tag=arch")
        self.assertEqual(status, 200)
        self.assertEqual(len(notes_list["notes"]), 1)

        status, notes_ranged = self._request_json("/api/notes?since=2020-01-01")
        self.assertEqual(status, 200)
        self.assertEqual(len(notes_ranged["notes"]), 1)

        untagged_note = self.storage.add_note("Untagged note", body="Plain")
        status, untagged_notes = self._request_json("/api/notes?untagged=true")
        self.assertEqual(status, 200)
        self.assertEqual([n["title"] for n in untagged_notes["notes"]], ["Untagged note"])
        self.storage.delete_note(untagged_note.id)

        status, conflict_notes = self._request_json("/api/notes?tag=arch&untagged=true")
        self.assertEqual(status, 400)

        status, bad_notes_range = self._request_json("/api/notes?since=bad-date")
        self.assertEqual(status, 400)

        status, single_note = self._request_json(f"/api/notes/{note_id}")
        self.assertEqual(status, 200)
        self.assertEqual(single_note["note"]["title"], "Design")

        status, missing_note = self._request_json("/api/notes/9999")
        self.assertEqual(status, 404)

        status, patched_note = self._request_json(
            f"/api/notes/{note_id}",
            method="PATCH",
            body={"title": "Design v2", "body": "REST + PATCH"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(patched_note["note"]["title"], "Design v2")
        self.assertEqual(patched_note["note"]["body"], "REST + PATCH")

        status, empty_note_patch = self._request_json(
            f"/api/notes/{note_id}", method="PATCH", body={}
        )
        self.assertEqual(status, 400)

        status, missing_note_patch = self._request_json(
            "/api/notes/9999", method="PATCH", body={"title": "Missing"}
        )
        self.assertEqual(status, 404)

        status, del_note = self._request_json(f"/api/notes/{note_id}", method="DELETE")
        self.assertEqual(status, 200)

        status, snippet = self._request_json(
            "/api/snippets",
            method="POST",
            body={"title": "Hello", "language": "python", "code": "print('hi')"},
        )
        self.assertEqual(status, 201)
        snippet_id = snippet["snippet"]["id"]

        status, snippets_list = self._request_json("/api/snippets?lang=python")
        self.assertEqual(status, 200)
        self.assertEqual(len(snippets_list["snippets"]), 1)

        status, bad_snip_range = self._request_json(
            "/api/snippets?since=2026-12-20&until=2026-12-10"
        )
        self.assertEqual(status, 400)

        tagged_snip = self.storage.add_snippet(
            "Tagged snip", language="python", code="x = 1", tags="util"
        )
        status, untagged_snips = self._request_json("/api/snippets?untagged=true")
        self.assertEqual(status, 200)
        self.assertEqual([s["title"] for s in untagged_snips["snippets"]], ["Hello"])
        self.storage.delete_snippet(tagged_snip.id)

        status, conflict_snips = self._request_json(
            "/api/snippets?tag=util&untagged=true"
        )
        self.assertEqual(status, 400)

        status, single_snip = self._request_json(f"/api/snippets/{snippet_id}")
        self.assertEqual(status, 200)
        self.assertEqual(single_snip["snippet"]["language"], "python")

        status, missing_snip_get = self._request_json("/api/snippets/9999")
        self.assertEqual(status, 404)

        status, lang_counts = self._request_json("/api/snippets/languages")
        self.assertEqual(status, 200)
        self.assertEqual(
            lang_counts["languages"], [{"language": "python", "count": 1}]
        )

        status, patched_snip = self._request_json(
            f"/api/snippets/{snippet_id}",
            method="PATCH",
            body={"title": "Hello v2", "code": "print('hello')"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(patched_snip["snippet"]["title"], "Hello v2")
        self.assertEqual(patched_snip["snippet"]["code"], "print('hello')")

        status, del_snip = self._request_json(f"/api/snippets/{snippet_id}", method="DELETE")
        self.assertEqual(status, 200)

        # Tags aggregation endpoint
        self.storage.add_task("Tag task", tags="api,cli")
        self.storage.add_note("Tag note", tags="api,docs")
        status, all_tags = self._request_json("/api/tags")
        self.assertEqual(status, 200)
        self.assertEqual(all_tags["entity"], "all")
        self.assertEqual(
            all_tags["tags"],
            [{"tag": "api", "count": 2}, {"tag": "cli", "count": 1}, {"tag": "docs", "count": 1}],
        )
        status, task_tags = self._request_json("/api/tags?entity=tasks")
        self.assertEqual(status, 200)
        self.assertEqual(
            task_tags["tags"], [{"tag": "api", "count": 1}, {"tag": "cli", "count": 1}]
        )
        status, bad_tags_entity = self._request_json("/api/tags?entity=invalid")
        self.assertEqual(status, 400)

        status, renamed_tags = self._request_json(
            "/api/tags/rename",
            method="POST",
            body={"old_tag": "cli", "new_tag": "terminal"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(renamed_tags["updated"]["total"], 1)

        status, bad_rename = self._request_json(
            "/api/tags/rename",
            method="POST",
            body={"old_tag": "terminal", "new_tag": "terminal"},
        )
        self.assertEqual(status, 400)

        status, removed_tag = self._request_json(
            "/api/tags/remove",
            method="POST",
            body={"tag": "terminal"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(removed_tag["tag"], "terminal")
        self.assertEqual(removed_tag["updated"]["total"], 1)

        status, bad_remove = self._request_json(
            "/api/tags/remove",
            method="POST",
            body={"tag": "   "},
        )
        self.assertEqual(status, 400)

        # Workspace search endpoint
        self.storage.add_habit("API review")
        status, search_res = self._request_json("/api/search?q=api")
        self.assertEqual(status, 200)
        self.assertEqual(search_res["query"], "api")
        self.assertEqual(search_res["entity"], "all")
        self.assertEqual(len(search_res["tasks"]), 1)
        self.assertEqual(len(search_res["notes"]), 1)
        self.assertEqual(len(search_res["habits"]), 1)

        status, scoped_search = self._request_json("/api/search?q=api&entity=tasks")
        self.assertEqual(status, 200)
        self.assertEqual(scoped_search["entity"], "tasks")
        self.assertEqual(len(scoped_search["tasks"]), 1)
        self.assertEqual(scoped_search["notes"], [])

        status, bad_search_entity = self._request_json("/api/search?q=api&entity=invalid")
        self.assertEqual(status, 400)

        status, bad_search = self._request_json("/api/search")
        self.assertEqual(status, 400)

    def test_focus_distribution_habit_check_all_and_filter_extensions(self) -> None:
        t1 = self.storage.add_task("First done")
        t2 = self.storage.add_task("Second done")
        self.storage.complete_task(t1.id)
        self.storage.complete_task(t2.id)
        with self.storage._connect() as conn:
            conn.execute(
                "UPDATE tasks SET completed_at = '2026-12-05T10:00:00+00:00' WHERE id = ?",
                (t1.id,),
            )
            conn.execute(
                "UPDATE tasks SET completed_at = '2026-12-20T10:00:00+00:00' WHERE id = ?",
                (t2.id,),
            )

        status, comp_tasks = self._request_json(
            "/api/tasks?completed_since=2026-12-10&sort=completed"
        )
        self.assertEqual(status, 200)
        self.assertEqual([t["id"] for t in comp_tasks["tasks"]], [t2.id])

        status, bad_comp = self._request_json(
            "/api/tasks?completed_since=2026-12-10&status=todo"
        )
        self.assertEqual(status, 400)

        self.storage.log_session("Short sprint", duration_minutes=10, on_date="2026-12-20")
        self.storage.log_session("Deep sprint", duration_minutes=60, on_date="2026-12-20")
        status, min_timer = self._request_json("/api/timer?min_minutes=30")
        self.assertEqual(status, 200)
        self.assertEqual([s["label"] for s in min_timer["sessions"]], ["Deep sprint"])

        status, bad_min_timer = self._request_json("/api/timer?min_minutes=0")
        self.assertEqual(status, 400)

        status, dist = self._request_json(
            "/api/stats/focus-distribution?days=7&end_date=2026-12-20"
        )
        self.assertEqual(status, 200)
        buckets = {item["bucket"]: item for item in dist["items"]}
        self.assertEqual(buckets["quick"]["sessions"], 1)
        self.assertEqual(buckets["deep"]["minutes"], 60)

        status, bad_dist = self._request_json("/api/stats/focus-distribution?days=0")
        self.assertEqual(status, 400)

        self.storage.add_note("Zebra note")
        self.storage.add_note("Alpha note")
        status, sorted_notes = self._request_json("/api/notes?sort=title")
        self.assertEqual(status, 200)
        self.assertEqual(
            [n["title"] for n in sorted_notes["notes"]],
            ["Alpha note", "Zebra note"],
        )

        self.storage.add_snippet("Zebra snip", "python", "z = 1")
        self.storage.add_snippet("Alpha snip", "bash", "echo a")
        status, sorted_snips = self._request_json("/api/snippets?sort=language")
        self.assertEqual(status, 200)
        self.assertEqual(
            [s["title"] for s in sorted_snips["snippets"]],
            ["Alpha snip", "Zebra snip"],
        )

        status, bad_sort = self._request_json("/api/notes?sort=invalid")
        self.assertEqual(status, 400)

        self.storage.add_habit("Habit one")
        self.storage.add_habit("Habit two")
        status, check_all = self._request_json(
            "/api/habits/check-all", method="POST", body={"date": "2026-12-20"}
        )
        self.assertEqual(status, 200)
        self.assertEqual(check_all["checked"], 2)
        self.assertEqual(check_all["date"], "2026-12-20")

        status, bad_check_all = self._request_json(
            "/api/habits/check-all", method="POST", body={"date": "bad-date"}
        )
        self.assertEqual(status, 400)

        status, habit_filtered = self._request_json("/api/habits?search=two&sort=name")
        self.assertEqual(status, 200)
        self.assertEqual([h["name"] for h in habit_filtered["habits"]], ["Habit two"])

        status, bad_habit_sort = self._request_json("/api/habits?sort=invalid")
        self.assertEqual(status, 400)

        status, uncheck_all = self._request_json(
            "/api/habits/uncheck-all", method="POST", body={"date": "2026-12-20"}
        )
        self.assertEqual(status, 200)
        self.assertEqual(uncheck_all["removed"], 2)
        self.assertEqual(uncheck_all["date"], "2026-12-20")

        status, bad_uncheck_all = self._request_json(
            "/api/habits/uncheck-all", method="POST", body={"date": "bad-date"}
        )
        self.assertEqual(status, 400)

        status, max_timer = self._request_json("/api/timer?max_minutes=20")
        self.assertEqual(status, 200)
        self.assertEqual([s["label"] for s in max_timer["sessions"]], ["Short sprint"])

        status, bad_range_timer = self._request_json("/api/timer?min_minutes=30&max_minutes=15")
        self.assertEqual(status, 400)

        status, title_tasks = self._request_json("/api/tasks?sort=title")
        self.assertEqual(status, 200)
        self.assertEqual([t["title"] for t in title_tasks["tasks"]], ["First done", "Second done"])

        status, vault_stats = self._request_json("/api/stats/vault?days=30")
        self.assertEqual(status, 200)
        self.assertEqual(vault_stats["total_notes"], 2)
        self.assertEqual(vault_stats["total_snippets"], 2)
        self.assertEqual(vault_stats["distinct_languages"], 2)

        status, bad_vault = self._request_json("/api/stats/vault?days=0")
        self.assertEqual(status, 400)

    def test_dashboard_html_and_css_assets(self) -> None:
        with urlopen(f"{self.base_url}/", timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            self.assertIn("text/html", resp.headers["Content-Type"])
            html = resp.read().decode("utf-8")
            self.assertIn("DevPulse Dashboard", html)
            self.assertIn('meta name="color-scheme"', html)
            self.assertIn("/static/styles.css", html)
            self.assertIn("/static/app.js", html)
            self.assertIn('value="overdue"', html)
            self.assertIn('value="due_soon"', html)
            self.assertIn('id="clear-done-tasks-btn"', html)
            self.assertIn('id="export-csv-btn"', html)
            self.assertIn('id="task-priority-filter"', html)
            self.assertIn('id="timer-task-select"', html)
            self.assertIn('id="vault-search"', html)
            self.assertIn('id="task-edit-dialog"', html)
            self.assertIn('id="snippet-lang-filter"', html)
            self.assertIn('id="priority-breakdown-list"', html)
            self.assertIn('id="tag-focus-list"', html)
            self.assertIn('id="focus-distribution-list"', html)
            self.assertIn('id="session-min-minutes"', html)
            self.assertIn('id="check-all-habits-btn"', html)
            self.assertIn('id="vault-sort"', html)
            self.assertIn('value="completed"', html)
            self.assertIn('id="workspace-search-form"', html)
            self.assertIn('id="tag-activity-list"', html)
            self.assertIn('id="tag-rename-form"', html)
            self.assertIn('id="note-edit-dialog"', html)
            self.assertIn('id="snippet-edit-dialog"', html)
            self.assertIn('id="habit-edit-dialog"', html)
            self.assertIn('id="session-edit-dialog"', html)
            self.assertIn('id="session-status-filter"', html)
            self.assertIn('id="habit-logs-dialog"', html)
            self.assertIn('id="task-tag-filter"', html)
            self.assertIn('id="vault-tag-filter"', html)
            self.assertIn('id="import-json-btn"', html)
            self.assertIn('id="activity-heatmap-grid"', html)
            self.assertIn('id="clear-stopped-sessions-btn"', html)
            self.assertIn('id="timer-log-date"', html)
            self.assertIn('id="standup-btn"', html)
            self.assertIn('id="standup-dialog"', html)
            self.assertIn('id="session-search"', html)
            self.assertIn('id="weekday-breakdown-list"', html)
            self.assertIn('id="period-comparison-list"', html)
            self.assertIn('id="task-since-filter"', html)
            self.assertIn('id="task-until-filter"', html)
            self.assertIn('value="no_due"', html)
            self.assertIn('value="oldest"', html)
            self.assertIn('id="session-link-filter"', html)
            self.assertIn('id="session-sort"', html)
            self.assertIn('id="habit-status-filter"', html)
            self.assertIn('value="due_today"', html)
            self.assertIn('value="stale"', html)
            self.assertIn('id="backlog-health-list"', html)
            self.assertIn('id="velocity-report-list"', html)
            self.assertIn('id="vault-stats-list"', html)
            self.assertIn('id="session-max-minutes"', html)
            self.assertIn('id="habit-search"', html)
            self.assertIn('id="habit-sort"', html)
            self.assertIn('id="uncheck-all-habits-btn"', html)
            self.assertIn('value="title"', html)

        with urlopen(f"{self.base_url}/static/styles.css", timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            self.assertIn("text/css", resp.headers["Content-Type"])
            css = resp.read().decode("utf-8")
            self.assertIn("color-scheme: light dark", css)
            self.assertIn(".habit-progress", css)
            self.assertIn(".modal-dialog", css)
            self.assertIn(".insights-grid", css)
            self.assertIn(".search-results", css)
            self.assertIn(".heatmap-grid", css)

        with urlopen(f"{self.base_url}/static/app.js", timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            self.assertIn("application/javascript", resp.headers["Content-Type"])
            js = resp.read().decode("utf-8")
            self.assertIn("/api/tasks", js)
            self.assertIn("/api/tasks/clear-done", js)
            self.assertIn("due_within", js)
            self.assertIn("habit-progress", js)
            self.assertIn("/api/timer/start", js)
            self.assertIn("/api/habits", js)
            self.assertIn("/api/stats/trends", js)
            self.assertIn("/api/notes", js)
            self.assertIn("/api/snippets", js)
            self.assertIn("/uncheck", js)
            self.assertIn("tasks_overdue", js)
            self.assertIn("active_day_streak", js)
            self.assertIn("task-priority-filter", js)
            self.assertIn("timer-task-select", js)
            self.assertIn("vault-search", js)
            self.assertIn("task-edit-dialog", js)
            self.assertIn("snippet-lang-filter", js)
            self.assertIn("/api/snippets/languages", js)
            self.assertIn("/api/stats/priorities", js)
            self.assertIn("/api/stats/focus-by-tag", js)
            self.assertIn("/api/stats/tags", js)
            self.assertIn("/api/search", js)
            self.assertIn("/api/tags/rename", js)
            self.assertIn("note-edit-dialog", js)
            self.assertIn("snippet-edit-dialog", js)
            self.assertIn("habit-edit-dialog", js)
            self.assertIn("session-edit-dialog", js)
            self.assertIn("/api/stats/focus-overview", js)
            self.assertIn("habit-logs-dialog", js)
            self.assertIn("/logs?limit=20", js)
            self.assertIn("task-tag-filter", js)
            self.assertIn("vault-tag-filter", js)
            self.assertIn("/api/tags", js)
            self.assertIn("/api/import", js)
            self.assertIn("/api/stats/activity", js)
            self.assertIn("/api/timer/clear-stopped", js)
            self.assertIn("/api/tags/remove", js)
            self.assertIn("/api/standup", js)
            self.assertIn("/api/stats/backlog", js)
            self.assertIn("session-link-filter", js)
            self.assertIn("session-sort", js)
            self.assertIn("habit-status-filter", js)
            self.assertIn("due_today", js)
            self.assertIn("stale_days", js)
            self.assertIn("no_due", js)
            self.assertIn("/api/stats/velocity", js)
            self.assertIn("/api/stats/weekdays", js)
            self.assertIn("/api/stats/compare", js)
            self.assertIn("session-search", js)
            self.assertIn("__untagged__", js)
            self.assertIn("/api/stats/focus-distribution", js)
            self.assertIn("/api/habits/check-all", js)
            self.assertIn("session-min-minutes", js)
            self.assertIn("session-max-minutes", js)
            self.assertIn("vault-sort", js)
            self.assertIn("/api/stats/vault", js)
            self.assertIn("/api/habits/uncheck-all", js)
            self.assertIn("habit-search", js)
            self.assertIn("habit-sort", js)

    def test_export_endpoint_formats(self) -> None:
        self.storage.add_task("Export via HTTP")
        with urlopen(f"{self.base_url}/api/export?format=json", timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            self.assertIn("application/json", resp.headers["Content-Type"])
            self.assertIn("devpulse-export.json", resp.headers["Content-Disposition"])
            payload = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(len(payload["tasks"]), 1)

        with urlopen(f"{self.base_url}/api/export?format=md&entity=tasks", timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            self.assertIn("text/markdown", resp.headers["Content-Type"])
            self.assertIn("Export via HTTP", resp.read().decode("utf-8"))

        status, err = self._request_json("/api/export?format=xml")
        self.assertEqual(status, 400)
        self.assertIn("error", err)

    def test_import_endpoint(self) -> None:
        snapshot = {
            "tasks": [{"id": 10, "title": "Imported via API", "priority": "high"}],
            "sessions": [
                {"label": "Imported sprint", "duration_minutes": 25, "task_id": 10}
            ],
            "notes": [{"title": "Imported note", "body": "Restored"}],
        }
        status, dry = self._request_json(
            "/api/import",
            method="POST",
            body={"snapshot": snapshot, "dry_run": True},
        )
        self.assertEqual(status, 200)
        self.assertTrue(dry["dry_run"])
        self.assertEqual(dry["total_imported"], 3)
        self.assertEqual(self.storage.list_tasks(), [])

        status, applied = self._request_json(
            "/api/import",
            method="POST",
            body=snapshot,
        )
        self.assertEqual(status, 200)
        self.assertFalse(applied["dry_run"])
        self.assertEqual(applied["tasks"], 1)
        self.assertEqual(applied["sessions"], 1)
        tasks = self.storage.list_tasks()
        sessions = self.storage.list_sessions()
        self.assertEqual(sessions[0].task_id, tasks[0].id)

        status, bad_dry = self._request_json(
            "/api/import",
            method="POST",
            body={"snapshot": snapshot, "dry_run": "yes"},
        )
        self.assertEqual(status, 400)

        status, bad_payload = self._request_json(
            "/api/import",
            method="POST",
            body={"tasks": [{"title": ""}]},
        )
        self.assertEqual(status, 400)

    def test_patch_and_payload_validation_edge_cases(self) -> None:
        status, bad_tags = self._request_json(
            "/api/tasks",
            method="POST",
            body={"title": "Bad tags", "tags": 123},  # type: ignore[dict-item]
        )
        self.assertEqual(status, 400)
        self.assertIn("tags", bad_tags["error"])

        status, created = self._request_json(
            "/api/tasks", method="POST", body={"title": "Valid"}
        )
        task_id = created["task"]["id"]

        status, bad_due = self._request_json(
            f"/api/tasks/{task_id}",
            method="PATCH",
            body={"due_date": 20261231},
        )
        self.assertEqual(status, 400)

        status, missing_snip = self._request_json(
            "/api/snippets/9999",
            method="PATCH",
            body={"title": "Missing"},
        )
        self.assertEqual(status, 404)

        status, unknown_patch = self._request_json(
            "/api/unknown/1",
            method="PATCH",
            body={"title": "Nope"},
        )
        self.assertEqual(status, 404)

        status, unknown_post = self._request_json(
            "/api/unknown",
            method="POST",
            body={"title": "Nope"},
        )
        self.assertEqual(status, 404)

        req = Request(
            f"{self.base_url}/api/tasks",
            data=b"[1, 2, 3]",
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with self.assertRaises(HTTPError) as ctx:
            urlopen(req, timeout=5)
        self.assertEqual(ctx.exception.code, 400)
        ctx.exception.close()


if __name__ == "__main__":
    unittest.main()
