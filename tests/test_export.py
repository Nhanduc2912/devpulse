"""Unit tests for DevPulse export utilities."""

from __future__ import annotations

import csv
import io
import json
import tempfile
import unittest
from pathlib import Path

from devpulse.analytics import (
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
from devpulse.export import (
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
from devpulse.storage import Storage


class ExportTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp_dir.name)
        self.storage = Storage(self.base / "export.db")
        t = self.storage.add_task("Implement export", priority="high", tags="cli,export")
        self.storage.log_session("Build exporter", duration_minutes=25, task_id=t.id)
        self.storage.add_note("Export design", body="Support JSON, CSV, MD", tags="docs")
        self.storage.add_snippet(
            "Hello", language="python", code="print('hi')", tags="cli,demo"
        )
        h = self.storage.add_habit("Daily code")
        self.storage.check_habit(h.id, on_date="2026-12-18")

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_export_snapshot_json_csv_and_markdown(self) -> None:
        json_out = export_snapshot(self.storage, fmt="json")
        parsed = json.loads(json_out)
        self.assertEqual(len(parsed["tasks"]), 1)
        self.assertEqual(len(parsed["sessions"]), 1)
        self.assertEqual(len(parsed["notes"]), 1)
        self.assertEqual(len(parsed["snippets"]), 1)
        self.assertEqual(len(parsed["habits"]), 1)

        csv_out = export_snapshot(self.storage, fmt="csv")
        rows = list(csv.reader(io.StringIO(csv_out)))
        self.assertEqual(rows[0][0], "entity")
        self.assertEqual([r[0] for r in rows[1:]], ["task", "session", "note", "snippet", "habit"])

        md_out = export_snapshot(self.storage, fmt="md")
        self.assertIn("# DevPulse Export", md_out)
        self.assertIn("## Tasks", md_out)
        self.assertIn("[task #1]", md_out)
        self.assertIn("(python) [cli, demo]", md_out)
        self.assertIn("```python", md_out)

    def test_export_snapshot_filtered_and_to_file(self) -> None:
        target = self.base / "backups" / "tasks.json"
        export_snapshot(self.storage, fmt="json", entity="tasks", output_path=target)
        self.assertTrue(target.exists())
        data = json.loads(target.read_text(encoding="utf-8"))
        self.assertIn("tasks", data)
        self.assertNotIn("notes", data)

    def test_export_stats_formats_and_validation(self) -> None:
        daily = compute_daily_stats(self.storage, target_date="2026-12-18")
        weekly = compute_weekly_stats(self.storage, end_date="2026-12-18")

        daily_json = json.loads(export_stats(daily, fmt="json"))
        self.assertEqual(daily_json["habit_checkins"], 1)

        weekly_csv = export_stats(weekly, fmt="csv")
        csv_rows = list(csv.reader(io.StringIO(weekly_csv)))
        self.assertEqual(len(csv_rows), 8)  # header + 7 days

        weekly_md = export_stats(weekly, fmt="md")
        self.assertIn("# Weekly Stats", weekly_md)

        trends = compute_trend_stats(self.storage, days=5, end_date="2026-12-18")
        trends_csv = export_stats(trends, fmt="csv")
        trend_rows = list(csv.reader(io.StringIO(trends_csv)))
        self.assertEqual(len(trend_rows), 6)  # header + 5 days
        trends_md = export_stats(trends, fmt="md")
        self.assertIn("# Trend Stats (5 days:", trends_md)

        with self.assertRaises(ValueError):
            export_snapshot(self.storage, fmt="xml")
        with self.assertRaises(ValueError):
            export_snapshot(self.storage, fmt="json", entity="unknown")
        with self.assertRaises(ValueError):
            export_stats(daily, fmt="yaml")

    def test_export_focus_summary_formats(self) -> None:
        items = compute_focus_by_task(self.storage)
        json_out = json.loads(export_focus_summary(items, fmt="json"))
        self.assertEqual(len(json_out["items"]), 1)
        self.assertEqual(json_out["items"][0]["minutes"], 25)

        csv_rows = list(csv.reader(io.StringIO(export_focus_summary(items, fmt="csv"))))
        self.assertEqual(csv_rows[0], ["task_id", "title", "sessions", "minutes"])
        self.assertEqual(csv_rows[1][1], "Implement export")

        md_out = export_focus_summary(items, fmt="md")
        self.assertIn("# Focus Time by Task", md_out)
        self.assertIn("#1 Implement export: 25m (1 sessions)", md_out)

        with self.assertRaises(ValueError):
            export_focus_summary(items, fmt="yaml")

    def test_export_priority_breakdown_formats(self) -> None:
        self.storage.complete_task(1)
        self.storage.add_task("Overdue medium", priority="medium", due_date="2020-01-01")
        items = compute_priority_breakdown(self.storage, as_of="2026-12-18")

        json_out = json.loads(export_priority_breakdown(items, fmt="json"))
        self.assertEqual(len(json_out["items"]), 3)
        self.assertEqual(json_out["items"][0]["priority"], "high")
        self.assertEqual(json_out["items"][0]["done"], 1)

        csv_rows = list(
            csv.reader(io.StringIO(export_priority_breakdown(items, fmt="csv")))
        )
        self.assertEqual(csv_rows[0], ["priority", "open", "done", "overdue", "total"])
        self.assertEqual(csv_rows[2][0], "medium")
        self.assertEqual(csv_rows[2][3], "1")

        md_out = export_priority_breakdown(items, fmt="md")
        self.assertIn("# Task Priority Breakdown", md_out)
        self.assertIn("- high: 0 open (0 overdue), 1 done (total: 1)", md_out)

        with self.assertRaises(ValueError):
            export_priority_breakdown(items, fmt="toml")

    def test_export_tag_focus_and_habit_progress_formats(self) -> None:
        tag_items = compute_focus_by_tag(self.storage)
        tag_json = json.loads(export_tag_focus(tag_items, fmt="json"))
        self.assertEqual([item["tag"] for item in tag_json["items"]], ["cli", "export"])

        tag_csv = list(csv.reader(io.StringIO(export_tag_focus(tag_items, fmt="csv"))))
        self.assertEqual(tag_csv[0], ["tag", "sessions", "minutes"])
        self.assertEqual(tag_csv[1], ["cli", "1", "25"])

        tag_md = export_tag_focus(tag_items, fmt="md")
        self.assertIn("# Focus Time by Tag", tag_md)
        self.assertIn("- cli: 25m (1 sessions)", tag_md)

        habit_items = compute_habit_progress(self.storage, as_of="2026-12-18")
        habit_json = json.loads(export_habit_progress(habit_items, fmt="json"))
        self.assertEqual(habit_json["items"][0]["name"], "Daily code")

        habit_csv = list(
            csv.reader(io.StringIO(export_habit_progress(habit_items, fmt="csv")))
        )
        self.assertEqual(habit_csv[0][0], "habit_id")
        self.assertEqual(habit_csv[1][2], "1")

        habit_md = export_habit_progress(habit_items, fmt="md")
        self.assertIn("# Habit Progress", habit_md)
        self.assertIn("Daily code: 1/7", habit_md)

        with self.assertRaises(ValueError):
            export_tag_focus(tag_items, fmt="xml")
        with self.assertRaises(ValueError):
            export_habit_progress(habit_items, fmt="yaml")

    def test_export_tag_breakdown_formats(self) -> None:
        items = compute_tag_breakdown(self.storage)
        json_out = json.loads(export_tag_breakdown(items, fmt="json"))
        self.assertEqual(json_out["items"][0]["tag"], "cli")
        self.assertEqual(json_out["items"][0]["focus_minutes"], 25)

        csv_rows = list(csv.reader(io.StringIO(export_tag_breakdown(items, fmt="csv"))))
        self.assertEqual(
            csv_rows[0],
            [
                "tag",
                "tasks_open",
                "tasks_done",
                "notes",
                "snippets",
                "focus_minutes",
                "total_items",
            ],
        )
        self.assertEqual(csv_rows[1][0], "cli")

        md_out = export_tag_breakdown(items, fmt="md")
        self.assertIn("# Tag Activity Breakdown", md_out)
        self.assertIn("- cli: 1 open / 0 done tasks", md_out)

        with self.assertRaises(ValueError):
            export_tag_breakdown(items, fmt="xml")

    def test_export_focus_overview_formats(self) -> None:
        overview = compute_focus_overview(self.storage)
        json_out = json.loads(export_focus_overview(overview, fmt="json"))
        self.assertEqual(json_out["completed_sessions"], 1)
        self.assertEqual(json_out["total_minutes"], 25)

        csv_rows = list(csv.reader(io.StringIO(export_focus_overview(overview, fmt="csv"))))
        self.assertEqual(csv_rows[0][0], "completed_sessions")
        self.assertEqual(csv_rows[1][2], "25")

        md_out = export_focus_overview(overview, fmt="md")
        self.assertIn("# Focus Session Overview", md_out)
        self.assertIn("Total focus time: 25m", md_out)

        with self.assertRaises(ValueError):
            export_focus_overview(overview, fmt="yaml")

    def test_import_snapshot_remaps_ids_and_supports_dry_run(self) -> None:
        backup_path = self.base / "backup.json"
        export_snapshot(self.storage, fmt="json", output_path=backup_path)

        target_db = Storage(self.base / "restored.db")
        # Pre-seed an existing habit with the same name (case-insensitive) and one log
        existing_habit = target_db.add_habit("daily code", target_per_week=7)
        target_db.check_habit(existing_habit.id, on_date="2026-12-18")

        dry = import_snapshot(target_db, backup_path, dry_run=True)
        self.assertEqual(dry["tasks"], 1)
        self.assertEqual(dry["sessions"], 1)
        self.assertEqual(dry["habits"], 0)
        self.assertEqual(dry["habit_logs"], 0)
        self.assertEqual(dry["skipped"], 2)
        self.assertEqual(target_db.list_tasks(), [])

        applied = import_snapshot(target_db, backup_path)
        self.assertEqual(applied["tasks"], 1)
        self.assertEqual(applied["sessions"], 1)
        self.assertEqual(applied["notes"], 1)
        self.assertEqual(applied["snippets"], 1)
        self.assertEqual(applied["skipped"], 2)
        restored_tasks = target_db.list_tasks()
        self.assertEqual(len(restored_tasks), 1)
        restored_sessions = target_db.list_sessions()
        self.assertEqual(restored_sessions[0].task_id, restored_tasks[0].id)

        with self.assertRaises(ValueError):
            import_snapshot(target_db, "{not json")
        with self.assertRaises(ValueError):
            import_snapshot(target_db, {"tasks": [{"title": ""}]})
        with self.assertRaises(ValueError):
            import_snapshot(target_db, backup_path, entity="invalid")

    def test_export_activity_heatmap_formats(self) -> None:
        items = compute_activity_heatmap(self.storage, days=3, end_date="2026-12-18")
        json_out = json.loads(export_activity_heatmap(items, fmt="json"))
        self.assertEqual(len(json_out["items"]), 3)
        self.assertEqual(json_out["items"][-1]["date"], "2026-12-18")

        csv_rows = list(csv.reader(io.StringIO(export_activity_heatmap(items, fmt="csv"))))
        self.assertEqual(csv_rows[0][0], "date")
        self.assertEqual(csv_rows[0][-1], "level")
        self.assertEqual(len(csv_rows), 4)

        md_out = export_activity_heatmap(items, fmt="md")
        self.assertIn("# Activity Heatmap", md_out)
        self.assertIn("2026-12-18:", md_out)

        with self.assertRaises(ValueError):
            export_activity_heatmap(items, fmt="toml")

    def test_export_weekday_breakdown_and_standup_formats(self) -> None:
        weekdays = compute_weekday_breakdown(
            self.storage, days=7, end_date="2026-12-18"
        )
        w_json = json.loads(export_weekday_breakdown(weekdays, fmt="json"))
        self.assertEqual(len(w_json["items"]), 7)

        w_csv = list(csv.reader(io.StringIO(export_weekday_breakdown(weekdays, fmt="csv"))))
        self.assertEqual(w_csv[0][0], "weekday")
        self.assertEqual(w_csv[0][-1], "total_events")
        self.assertEqual(len(w_csv), 8)

        w_md = export_weekday_breakdown(weekdays, fmt="md")
        self.assertIn("# Weekday Productivity Breakdown", w_md)
        self.assertIn("- Friday:", w_md)

        report = build_standup_report(self.storage, target_date="2026-12-18")
        s_json = json.loads(export_standup_report(report, fmt="json"))
        self.assertEqual(s_json["date"], "2026-12-18")

        s_csv = list(csv.reader(io.StringIO(export_standup_report(report, fmt="csv"))))
        self.assertEqual(s_csv[0], ["section", "item", "priority", "due_date"])
        self.assertTrue(any(row[0] == "planned" for row in s_csv[1:]))

        s_md = export_standup_report(report, fmt="md")
        self.assertIn("# Daily Standup (2026-12-18)", s_md)
        self.assertIn("Implement export", s_md)

        with self.assertRaises(ValueError):
            export_weekday_breakdown(weekdays, fmt="xml")
        with self.assertRaises(ValueError):
            export_standup_report(report, fmt="yaml")

    def test_export_period_comparison_formats(self) -> None:
        comp = compute_period_comparison(self.storage, days=7, end_date="2026-12-18")
        c_json = json.loads(export_period_comparison(comp, fmt="json"))
        self.assertEqual(c_json["window_days"], 7)
        self.assertEqual(len(c_json["metrics"]), 7)

        c_csv = list(csv.reader(io.StringIO(export_period_comparison(comp, fmt="csv"))))
        self.assertEqual(
            c_csv[0], ["metric", "label", "current", "previous", "delta", "change_pct"]
        )
        self.assertEqual(len(c_csv), 8)

        c_md = export_period_comparison(comp, fmt="md")
        self.assertIn("# Period Comparison (7d:", c_md)
        self.assertIn("Habit check-ins:", c_md)

        with self.assertRaises(ValueError):
            export_period_comparison(comp, fmt="xml")

    def test_export_backlog_health_formats(self) -> None:
        health = compute_backlog_health(self.storage, stale_days=14, as_of="2026-12-18")
        b_json = json.loads(export_backlog_health(health, fmt="json"))
        self.assertEqual(b_json["as_of"], "2026-12-18")
        self.assertEqual(b_json["open_tasks"], 1)

        b_csv = list(csv.reader(io.StringIO(export_backlog_health(health, fmt="csv"))))
        self.assertEqual(b_csv[0][:4], ["as_of", "stale_days", "total_tasks", "open_tasks"])
        self.assertEqual(len(b_csv), 2)

        b_md = export_backlog_health(health, fmt="md")
        self.assertIn("# Backlog Health (2026-12-18)", b_md)
        self.assertIn("Oldest open task:", b_md)

        with self.assertRaises(ValueError):
            export_backlog_health(health, fmt="yaml")

    def test_export_velocity_report_formats(self) -> None:
        report = compute_velocity_stats(self.storage, weeks=2, end_date="2026-12-18")
        v_json = json.loads(export_velocity_report(report, fmt="json"))
        self.assertEqual(v_json["window_weeks"], 2)
        self.assertEqual(len(v_json["weeks"]), 2)

        v_csv = list(csv.reader(io.StringIO(export_velocity_report(report, fmt="csv"))))
        self.assertEqual(
            v_csv[0][:4],
            ["week_start", "week_end", "tasks_created", "tasks_completed"],
        )
        self.assertEqual(v_csv[0][-1], "avg_lead_days")
        self.assertEqual(len(v_csv), 3)

        v_md = export_velocity_report(report, fmt="md")
        self.assertIn("# Weekly Velocity (2w:", v_md)
        self.assertIn("Average:", v_md)

        with self.assertRaises(ValueError):
            export_velocity_report(report, fmt="toml")

    def test_export_focus_distribution_formats(self) -> None:
        self.storage.log_session("Deep block", duration_minutes=60)
        buckets = compute_focus_distribution(self.storage)

        d_json = json.loads(export_focus_distribution(buckets, fmt="json"))
        self.assertEqual(len(d_json["items"]), 4)
        self.assertEqual(d_json["items"][1]["bucket"], "standard")
        self.assertEqual(d_json["items"][1]["sessions"], 1)
        self.assertEqual(d_json["items"][3]["minutes"], 60)

        d_csv = list(csv.reader(io.StringIO(export_focus_distribution(buckets, fmt="csv"))))
        self.assertEqual(
            d_csv[0],
            ["bucket", "label", "sessions", "minutes", "session_pct", "minute_pct"],
        )
        self.assertEqual(len(d_csv), 5)

        d_md = export_focus_distribution(buckets, fmt="md")
        self.assertIn("# Focus Duration Distribution", d_md)
        self.assertIn("- 15-29m (standard): 1 sessions", d_md)

        with self.assertRaises(ValueError):
            export_focus_distribution(buckets, fmt="xml")

    def test_export_vault_stats_formats(self) -> None:
        stats = compute_vault_stats(self.storage, days=30)

        v_json = json.loads(export_vault_stats(stats, fmt="json"))
        self.assertEqual(v_json["total_notes"], 1)
        self.assertEqual(v_json["total_snippets"], 1)
        self.assertEqual(v_json["languages"][0]["language"], "python")

        v_csv = list(csv.reader(io.StringIO(export_vault_stats(stats, fmt="csv"))))
        self.assertEqual(v_csv[0][:4], ["window_days", "start_date", "end_date", "total_notes"])
        self.assertEqual(len(v_csv), 2)

        v_md = export_vault_stats(stats, fmt="md")
        self.assertIn("# Knowledge Vault Stats (30d:", v_md)
        self.assertIn("- python: 1 snippets (100.0%)", v_md)

        with self.assertRaises(ValueError):
            export_vault_stats(stats, fmt="yaml")


if __name__ == "__main__":
    unittest.main()
