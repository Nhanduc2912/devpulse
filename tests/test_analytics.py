"""Unit tests for DevPulse productivity analytics."""

from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from devpulse.analytics import (
    build_dashboard_summary,
    build_standup_report,
    compute_active_day_streak,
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
from devpulse.storage import Storage


class AnalyticsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp_dir.name) / "analytics.db"
        self.storage = Storage(self.db_path)

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def _seed_dated_records(self) -> None:
        t1 = self.storage.add_task("Ship analytics")
        t2 = self.storage.add_task("Write tests")
        self.storage.complete_task(t1.id)
        s1 = self.storage.log_session("Deep focus", duration_minutes=45, task_id=t1.id)
        s2 = self.storage.log_session("Earlier focus", duration_minutes=30)
        n1 = self.storage.add_note("Design memo", body="Keep metrics clean")
        sn1 = self.storage.add_snippet("List comp", language="python", code="[x for x in xs]")
        h1 = self.storage.add_habit("Daily code")
        self.storage.check_habit(h1.id, on_date="2026-12-18")
        self.storage.check_habit(h1.id, on_date="2026-12-15")
        self.storage.check_habit(h1.id, on_date="2026-12-01")  # outside 7-day window

        conn = sqlite3.connect(self.db_path)
        conn.execute(
            "UPDATE tasks SET created_at = '2026-12-18T10:00:00+00:00', "
            "completed_at = '2026-12-18T11:00:00+00:00' WHERE id = ?",
            (t1.id,),
        )
        conn.execute(
            "UPDATE tasks SET created_at = '2026-12-15T09:00:00+00:00' WHERE id = ?",
            (t2.id,),
        )
        conn.execute(
            "UPDATE focus_sessions SET started_at = '2026-12-18T12:00:00+00:00', "
            "ended_at = '2026-12-18T12:45:00+00:00' WHERE id = ?",
            (s1.id,),
        )
        conn.execute(
            "UPDATE focus_sessions SET started_at = '2026-12-14T14:00:00+00:00', "
            "ended_at = '2026-12-14T14:30:00+00:00' WHERE id = ?",
            (s2.id,),
        )
        conn.execute(
            "UPDATE notes SET created_at = '2026-12-18T13:00:00+00:00' WHERE id = ?",
            (n1.id,),
        )
        conn.execute(
            "UPDATE snippets SET created_at = '2026-12-16T08:00:00+00:00' WHERE id = ?",
            (sn1.id,),
        )
        conn.commit()
        conn.close()

    def test_compute_daily_stats(self) -> None:
        self._seed_dated_records()
        daily = compute_daily_stats(self.storage, target_date="2026-12-18")
        self.assertEqual(daily.date, "2026-12-18")
        self.assertEqual(daily.tasks_created, 1)
        self.assertEqual(daily.tasks_completed, 1)
        self.assertEqual(daily.focus_sessions, 1)
        self.assertEqual(daily.focus_minutes, 45)
        self.assertEqual(daily.notes_created, 1)
        self.assertEqual(daily.snippets_created, 0)
        self.assertEqual(daily.habit_checkins, 1)
        self.assertEqual(daily.to_dict()["focus_minutes"], 45)

    def test_compute_weekly_stats(self) -> None:
        self._seed_dated_records()
        weekly = compute_weekly_stats(self.storage, end_date="2026-12-18")
        self.assertEqual(weekly.start_date, "2026-12-12")
        self.assertEqual(weekly.end_date, "2026-12-18")
        self.assertEqual(len(weekly.days), 7)
        self.assertEqual(weekly.tasks_created, 2)
        self.assertEqual(weekly.tasks_completed, 1)
        self.assertEqual(weekly.focus_sessions, 2)
        self.assertEqual(weekly.focus_minutes, 75)
        self.assertEqual(weekly.notes_created, 1)
        self.assertEqual(weekly.snippets_created, 1)
        self.assertEqual(weekly.habit_checkins, 2)
        self.assertEqual(weekly.active_habits, 1)

    def test_invalid_date_raises(self) -> None:
        with self.assertRaises(ValueError):
            compute_daily_stats(self.storage, target_date="not-a-date")
        with self.assertRaises(ValueError):
            compute_weekly_stats(self.storage, end_date="2026-02-31")
        with self.assertRaises(ValueError):
            compute_trend_stats(self.storage, days=0)
        with self.assertRaises(ValueError):
            compute_trend_stats(self.storage, days=91)

    def test_compute_trend_stats_and_dashboard_summary(self) -> None:
        self._seed_dated_records()
        trend = compute_trend_stats(self.storage, days=18, end_date="2026-12-18")
        self.assertEqual(trend.window_days, 18)
        self.assertEqual(trend.start_date, "2026-12-01")
        self.assertEqual(trend.end_date, "2026-12-18")
        self.assertEqual(len(trend.days), 18)
        self.assertEqual(trend.habit_checkins, 3)
        self.assertEqual(trend.focus_minutes, 75)
        self.assertEqual(trend.to_dict()["window_days"], 18)

        summary = build_dashboard_summary(self.storage, target_date="2026-12-18")
        self.assertEqual(summary["date"], "2026-12-18")
        self.assertEqual(summary["counts"]["tasks_total"], 2)
        self.assertEqual(summary["counts"]["tasks_open"], 1)
        self.assertEqual(summary["counts"]["tasks_done"], 1)
        self.assertEqual(summary["counts"]["tasks_overdue"], 0)
        self.assertEqual(summary["counts"]["task_completion_rate"], 50.0)
        self.assertEqual(summary["counts"]["habits"], 1)
        self.assertEqual(summary["top_streak"], 1)
        self.assertIsNone(summary["active_session"])

        self.storage.add_task("Late task", due_date="2026-12-10")
        summary_with_overdue = build_dashboard_summary(
            self.storage, target_date="2026-12-18"
        )
        self.assertEqual(summary_with_overdue["counts"]["tasks_overdue"], 1)

    def test_compute_focus_by_task(self) -> None:
        self._seed_dated_records()
        all_focus = compute_focus_by_task(self.storage)
        self.assertEqual(len(all_focus), 2)
        self.assertEqual(all_focus[0].title, "Ship analytics")
        self.assertEqual(all_focus[0].minutes, 45)
        self.assertEqual(all_focus[0].sessions, 1)
        self.assertIsNone(all_focus[1].task_id)
        self.assertEqual(all_focus[1].title, "Unlinked focus")
        self.assertEqual(all_focus[1].minutes, 30)

        recent = compute_focus_by_task(self.storage, days=2, end_date="2026-12-18")
        self.assertEqual(len(recent), 1)
        self.assertEqual(recent[0].to_dict()["minutes"], 45)

        with self.assertRaises(ValueError):
            compute_focus_by_task(self.storage, days=0)

    def test_compute_priority_breakdown_and_active_day_streak(self) -> None:
        t_high = self.storage.add_task("Urgent fix", priority="high", due_date="2026-12-10")
        t_med = self.storage.add_task("Medium task", priority="medium", due_date="2026-12-25")
        self.storage.add_task("Low task", priority="low")
        self.storage.complete_task(t_med.id)

        breakdown = compute_priority_breakdown(self.storage, as_of="2026-12-18")
        by_prio = {item.priority: item for item in breakdown}
        self.assertEqual([item.priority for item in breakdown], ["high", "medium", "low"])
        self.assertEqual(by_prio["high"].open, 1)
        self.assertEqual(by_prio["high"].overdue, 1)
        self.assertEqual(by_prio["medium"].done, 1)
        self.assertEqual(by_prio["low"].total, 1)
        self.assertEqual(by_prio["high"].to_dict()["overdue"], 1)

        # Active days: 2026-12-16 (snippet), 2026-12-18 (task/session/note/habit)
        # Add activity on 2026-12-17 so 16..18 forms a 3-day streak
        h = self.storage.add_habit("Streak test")
        self.storage.check_habit(h.id, on_date="2026-12-16")
        self.storage.check_habit(h.id, on_date="2026-12-17")
        self.storage.check_habit(h.id, on_date="2026-12-18")
        self.assertEqual(compute_active_day_streak(self.storage, as_of="2026-12-18"), 3)
        self.assertEqual(compute_active_day_streak(self.storage, as_of="2026-12-19"), 3)
        self.assertEqual(compute_active_day_streak(self.storage, as_of="2026-12-21"), 0)

        summary = build_dashboard_summary(self.storage, target_date="2026-12-18")
        self.assertEqual(summary["active_day_streak"], 3)
        self.assertGreaterEqual(t_high.id, 1)

    def test_compute_habit_progress_and_due_soon_summary(self) -> None:
        h1 = self.storage.add_habit("Code daily", target_per_week=2)
        h2 = self.storage.add_habit("Read docs", target_per_week=5)
        self.storage.check_habit(h1.id, on_date="2026-12-17")
        self.storage.check_habit(h1.id, on_date="2026-12-18")
        self.storage.check_habit(h2.id, on_date="2026-12-18")

        self.storage.add_task("Due soon", due_date="2026-12-22")
        self.storage.add_task("Due later", due_date="2026-12-30")

        progress = compute_habit_progress(self.storage, as_of="2026-12-18")
        self.assertEqual(len(progress), 2)
        self.assertTrue(progress[0].on_track)
        self.assertEqual(progress[0].remaining, 0)
        self.assertEqual(progress[0].completion_pct, 100.0)
        self.assertFalse(progress[1].on_track)
        self.assertEqual(progress[1].remaining, 4)
        self.assertEqual(progress[1].completion_pct, 20.0)
        self.assertEqual(progress[1].to_dict()["name"], "Read docs")

        summary = build_dashboard_summary(self.storage, target_date="2026-12-18")
        self.assertEqual(summary["counts"]["tasks_due_soon"], 1)
        self.assertEqual(summary["counts"]["habits_on_track"], 1)

        with self.assertRaises(ValueError):
            compute_habit_progress(self.storage, as_of="bad-date")

    def test_compute_focus_by_tag(self) -> None:
        t_api = self.storage.add_task("API work", tags="api,backend")
        t_plain = self.storage.add_task("Plain work")
        self.storage.log_session("Build endpoint", duration_minutes=40, task_id=t_api.id)
        self.storage.log_session("Cleanup", duration_minutes=15, task_id=t_plain.id)
        self.storage.log_session("Ad-hoc", duration_minutes=20)

        by_tag = compute_focus_by_tag(self.storage)
        tag_map = {item.tag: item for item in by_tag}
        self.assertEqual(tag_map["api"].minutes, 40)
        self.assertEqual(tag_map["backend"].sessions, 1)
        self.assertEqual(tag_map["untagged"].minutes, 15)
        self.assertEqual(tag_map["unlinked"].minutes, 20)
        self.assertEqual(tag_map["api"].to_dict()["tag"], "api")

        with self.assertRaises(ValueError):
            compute_focus_by_tag(self.storage, days=0)

    def test_compute_tag_breakdown(self) -> None:
        t1 = self.storage.add_task("API design", tags="api,backend")
        t2 = self.storage.add_task("API docs", tags="api,docs")
        self.storage.complete_task(t2.id)
        self.storage.log_session("API coding", duration_minutes=40, task_id=t1.id)
        self.storage.add_note("Doc notes", tags="docs")
        self.storage.add_snippet("Helper", language="python", code="pass", tags="backend")

        breakdown = compute_tag_breakdown(self.storage)
        by_tag = {item.tag: item for item in breakdown}
        self.assertEqual(breakdown[0].tag, "api")
        self.assertEqual(by_tag["api"].tasks_open, 1)
        self.assertEqual(by_tag["api"].tasks_done, 1)
        self.assertEqual(by_tag["api"].focus_minutes, 40)
        self.assertEqual(by_tag["api"].total_items, 2)
        self.assertEqual(by_tag["docs"].notes, 1)
        self.assertEqual(by_tag["backend"].snippets, 1)
        self.assertEqual(by_tag["backend"].to_dict()["focus_minutes"], 40)

        with self.assertRaises(ValueError):
            compute_tag_breakdown(self.storage, days=0)

    def test_compute_focus_overview(self) -> None:
        self._seed_dated_records()
        self.storage.start_timer("Interrupted")
        stopped = self.storage.stop_timer(completed=False)
        assert stopped is not None
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "UPDATE focus_sessions SET started_at = '2026-12-18T15:00:00+00:00', "
                "ended_at = '2026-12-18T15:05:00+00:00' WHERE id = ?",
                (stopped.id,),
            )
            conn.commit()
        conn.close()

        overall = compute_focus_overview(self.storage)
        self.assertEqual(overall.completed_sessions, 2)
        self.assertEqual(overall.stopped_sessions, 1)
        self.assertEqual(overall.total_minutes, 75)
        self.assertEqual(overall.average_minutes, 37.5)
        self.assertEqual(overall.longest_minutes, 45)
        self.assertEqual(overall.linked_minutes, 45)
        self.assertEqual(overall.unlinked_minutes, 30)
        self.assertEqual(overall.active_days, 2)
        self.assertEqual(overall.to_dict()["total_minutes"], 75)

        windowed = compute_focus_overview(self.storage, days=2, end_date="2026-12-18")
        self.assertEqual(windowed.completed_sessions, 1)
        self.assertEqual(windowed.stopped_sessions, 1)
        self.assertEqual(windowed.total_minutes, 45)

        with self.assertRaises(ValueError):
            compute_focus_overview(self.storage, days=366)

    def test_compute_activity_heatmap(self) -> None:
        self._seed_dated_records()
        heatmap = compute_activity_heatmap(self.storage, days=4, end_date="2026-12-18")
        self.assertEqual([d.date for d in heatmap], ["2026-12-15", "2026-12-16", "2026-12-17", "2026-12-18"])
        by_date = {d.date: d for d in heatmap}
        self.assertEqual(by_date["2026-12-15"].total_events, 1)
        self.assertEqual(by_date["2026-12-15"].level, 1)
        self.assertEqual(by_date["2026-12-16"].total_events, 1)
        self.assertEqual(by_date["2026-12-17"].total_events, 0)
        self.assertEqual(by_date["2026-12-17"].level, 0)
        self.assertEqual(by_date["2026-12-18"].total_events, 4)
        self.assertEqual(by_date["2026-12-18"].level, 4)
        self.assertEqual(by_date["2026-12-18"].to_dict()["focus_minutes"], 45)

        with self.assertRaises(ValueError):
            compute_activity_heatmap(self.storage, days=0)
        with self.assertRaises(ValueError):
            compute_activity_heatmap(self.storage, days=366)

    def test_compute_weekday_breakdown_and_standup_report(self) -> None:
        self._seed_dated_records()
        # 2026-12-18 is a Friday (weekday_index=4); 2026-12-14 is a Monday (0)
        weekdays = compute_weekday_breakdown(
            self.storage, days=7, end_date="2026-12-18"
        )
        self.assertEqual(len(weekdays), 7)
        by_day = {item.weekday: item for item in weekdays}
        self.assertEqual(by_day["Friday"].tasks_completed, 1)
        self.assertEqual(by_day["Friday"].focus_minutes, 45)
        self.assertEqual(by_day["Friday"].notes_created, 1)
        self.assertEqual(by_day["Friday"].habit_checkins, 1)
        self.assertEqual(by_day["Monday"].focus_minutes, 30)
        self.assertEqual(by_day["Wednesday"].snippets_created, 1)
        self.assertEqual(by_day["Friday"].to_dict()["weekday_index"], 4)

        with self.assertRaises(ValueError):
            compute_weekday_breakdown(self.storage, days=0)
        with self.assertRaises(ValueError):
            compute_weekday_breakdown(self.storage, days=366)

        yday_task = self.storage.add_task("Yesterday win", priority="high")
        self.storage.complete_task(yday_task.id)
        conn = sqlite3.connect(self.db_path)
        try:
            conn.execute(
                "UPDATE tasks SET completed_at = '2026-12-17T16:00:00+00:00' WHERE id = ?",
                (yday_task.id,),
            )
            conn.commit()
        finally:
            conn.close()
        self.storage.add_task("Overdue blocker", priority="high", due_date="2026-12-10")
        self.storage.add_habit("Evening reading")

        report = build_standup_report(self.storage, target_date="2026-12-18")
        self.assertEqual(report.date, "2026-12-18")
        self.assertEqual(report.previous_date, "2026-12-17")
        self.assertEqual([t["title"] for t in report.completed_yesterday], ["Yesterday win"])
        self.assertEqual([t["title"] for t in report.completed_today], ["Ship analytics"])
        self.assertEqual(report.focus_minutes_today, 45)
        self.assertEqual([t["title"] for t in report.overdue_tasks], ["Overdue blocker"])
        self.assertEqual([t["title"] for t in report.planned_tasks], ["Write tests"])
        self.assertEqual(report.pending_habits, ("Evening reading",))
        self.assertEqual(report.to_dict()["active_day_streak"], 5)

    def test_compute_period_comparison(self) -> None:
        self._seed_dated_records()
        # Current 4d window: Dec 15..18; previous 4d window: Dec 11..14
        comp = compute_period_comparison(self.storage, days=4, end_date="2026-12-18")
        self.assertEqual(comp.window_days, 4)
        self.assertEqual(comp.current_start, "2026-12-15")
        self.assertEqual(comp.current_end, "2026-12-18")
        self.assertEqual(comp.previous_start, "2026-12-11")
        self.assertEqual(comp.previous_end, "2026-12-14")

        by_metric = {item.metric: item for item in comp.metrics}
        self.assertEqual(by_metric["tasks_completed"].current, 1)
        self.assertEqual(by_metric["tasks_completed"].previous, 0)
        self.assertEqual(by_metric["tasks_completed"].delta, 1)
        self.assertIsNone(by_metric["tasks_completed"].change_pct)

        # Dec 18 had 45m focus vs Dec 14 30m focus => +15m (+50.0%)
        self.assertEqual(by_metric["focus_minutes"].current, 45)
        self.assertEqual(by_metric["focus_minutes"].previous, 30)
        self.assertEqual(by_metric["focus_minutes"].delta, 15)
        self.assertEqual(by_metric["focus_minutes"].change_pct, 50.0)
        self.assertEqual(comp.to_dict()["metrics"][1]["delta"], 15)

        with self.assertRaises(ValueError):
            compute_period_comparison(self.storage, days=0)
        with self.assertRaises(ValueError):
            compute_period_comparison(self.storage, days=91)

    def test_compute_backlog_health(self) -> None:
        empty = compute_backlog_health(self.storage, as_of="2026-12-20")
        self.assertEqual(empty.total_tasks, 0)
        self.assertEqual(empty.completion_rate, 0.0)
        self.assertIsNone(empty.avg_completion_days)
        self.assertIsNone(empty.oldest_open_days)

        t_stale = self.storage.add_task("Legacy cleanup")
        t_today = self.storage.add_task("Release prep", due_date="2026-12-20")
        t_overdue = self.storage.add_task("Expired bug", due_date="2026-12-18")
        t_done = self.storage.add_task("Ship parser")
        self.storage.complete_task(t_done.id)

        with self.storage._connect() as conn:
            conn.execute(
                "UPDATE tasks SET created_at = '2026-12-01T10:00:00+00:00' WHERE id = ?",
                (t_stale.id,),
            )
            conn.execute(
                "UPDATE tasks SET created_at = '2026-12-15T10:00:00+00:00' WHERE id = ?",
                (t_today.id,),
            )
            conn.execute(
                "UPDATE tasks SET created_at = '2026-12-16T10:00:00+00:00' WHERE id = ?",
                (t_overdue.id,),
            )
            conn.execute(
                "UPDATE tasks SET created_at = '2026-12-10T10:00:00+00:00', "
                "completed_at = '2026-12-13T10:00:00+00:00' WHERE id = ?",
                (t_done.id,),
            )

        health = compute_backlog_health(self.storage, stale_days=14, as_of="2026-12-20")
        self.assertEqual(health.total_tasks, 4)
        self.assertEqual(health.open_tasks, 3)
        self.assertEqual(health.done_tasks, 1)
        self.assertEqual(health.completion_rate, 25.0)
        self.assertEqual(health.overdue_tasks, 1)
        self.assertEqual(health.due_today_tasks, 1)
        self.assertEqual(health.due_soon_tasks, 1)
        self.assertEqual(health.no_due_tasks, 1)
        self.assertEqual(health.stale_open_tasks, 1)
        self.assertEqual(health.avg_completion_days, 3.0)
        self.assertEqual(health.oldest_open_days, 19)
        self.assertEqual(health.oldest_open_task_id, t_stale.id)
        self.assertEqual(health.oldest_open_task_title, "Legacy cleanup")
        self.assertEqual(health.to_dict()["stale_days"], 14)

        with self.assertRaises(ValueError):
            compute_backlog_health(self.storage, stale_days=0)
        with self.assertRaises(ValueError):
            compute_backlog_health(self.storage, stale_days=366)

    def test_compute_velocity_stats(self) -> None:
        self._seed_dated_records()
        # _seed_dated_records has:
        # - Dec 14: 30m focus
        # - Dec 16: 1 snippet
        # - Dec 18: 1 completed task (created & completed Dec 18 => 0.0d lead), 45m focus, 1 note, 1 habit
        # 2 weeks ending 2026-12-18:
        # Week 1: 2026-12-05..2026-12-11 (empty)
        # Week 2: 2026-12-12..2026-12-18
        report = compute_velocity_stats(self.storage, weeks=2, end_date="2026-12-18")
        self.assertEqual(report.window_weeks, 2)
        self.assertEqual(report.start_date, "2026-12-05")
        self.assertEqual(report.end_date, "2026-12-18")
        self.assertEqual(len(report.weeks), 2)
        self.assertEqual(report.total_tasks_completed, 1)
        self.assertEqual(report.total_focus_minutes, 75)
        self.assertEqual(report.avg_tasks_per_week, 0.5)
        self.assertEqual(report.avg_focus_minutes_per_week, 37.5)

        w1, w2 = report.weeks
        self.assertEqual(w1.tasks_completed, 0)
        self.assertIsNone(w1.avg_lead_days)
        self.assertEqual(w2.week_start, "2026-12-12")
        self.assertEqual(w2.week_end, "2026-12-18")
        self.assertEqual(w2.tasks_completed, 1)
        self.assertEqual(w2.focus_minutes, 75)
        self.assertEqual(w2.notes_created, 1)
        self.assertEqual(w2.snippets_created, 1)
        self.assertEqual(w2.habit_checkins, 2)
        self.assertEqual(w2.avg_lead_days, 0.0)
        self.assertEqual(len(report.to_dict()["weeks"]), 2)

        with self.assertRaises(ValueError):
            compute_velocity_stats(self.storage, weeks=0)
        with self.assertRaises(ValueError):
            compute_velocity_stats(self.storage, weeks=27)

    def test_compute_focus_distribution(self) -> None:
        empty = compute_focus_distribution(self.storage)
        self.assertEqual([b.bucket for b in empty], ["quick", "standard", "focus", "deep"])
        self.assertTrue(all(b.sessions == 0 and b.minute_pct == 0.0 for b in empty))

        self.storage.log_session("Warmup", duration_minutes=10, on_date="2026-12-18")
        self.storage.log_session("Pomodoro", duration_minutes=25, on_date="2026-12-18")
        self.storage.log_session("Deep block", duration_minutes=45, on_date="2026-12-16")
        self.storage.log_session("Marathon", duration_minutes=70, on_date="2026-12-01")
        self.storage.start_timer("Aborted", duration_minutes=20)
        self.storage.stop_timer(completed=False)

        all_buckets = {
            b.bucket: b for b in compute_focus_distribution(self.storage)
        }
        self.assertEqual(all_buckets["quick"].sessions, 1)
        self.assertEqual(all_buckets["quick"].minutes, 10)
        self.assertEqual(all_buckets["standard"].sessions, 1)
        self.assertEqual(all_buckets["focus"].sessions, 1)
        self.assertEqual(all_buckets["deep"].sessions, 1)
        self.assertEqual(all_buckets["deep"].minutes, 70)
        self.assertEqual(all_buckets["quick"].session_pct, 25.0)
        self.assertEqual(all_buckets["deep"].to_dict()["label"], "60m+")

        windowed = {
            b.bucket: b
            for b in compute_focus_distribution(
                self.storage, days=7, end_date="2026-12-18"
            )
        }
        self.assertEqual(windowed["deep"].sessions, 0)
        self.assertEqual(windowed["focus"].minutes, 45)

        with self.assertRaises(ValueError):
            compute_focus_distribution(self.storage, days=0)
        with self.assertRaises(ValueError):
            compute_focus_distribution(self.storage, days=True)

    def test_compute_vault_stats(self) -> None:
        empty = compute_vault_stats(self.storage, days=7, end_date="2026-12-18")
        self.assertEqual(empty.total_items, 0)
        self.assertEqual(empty.languages, ())

        n1 = self.storage.add_note("Arch", body="SQLite", tags="arch,db")
        n2 = self.storage.add_note("Scratch", body="Temp")
        s1 = self.storage.add_snippet("Load", "python", "json.loads(x)", tags="json")
        s2 = self.storage.add_snippet("Dump", "python", "json.dumps(x)", tags="json,db")
        s3 = self.storage.add_snippet("Run", "bash", "echo ok")
        with self.storage._connect() as conn:
            conn.execute(
                "UPDATE notes SET created_at = '2026-12-18T09:00:00+00:00' WHERE id = ?",
                (n1.id,),
            )
            conn.execute(
                "UPDATE notes SET created_at = '2026-11-01T09:00:00+00:00' WHERE id = ?",
                (n2.id,),
            )
            conn.execute(
                "UPDATE snippets SET created_at = '2026-12-15T09:00:00+00:00' WHERE id IN (?, ?)",
                (s1.id, s2.id),
            )
            conn.execute(
                "UPDATE snippets SET created_at = '2026-11-01T09:00:00+00:00' WHERE id = ?",
                (s3.id,),
            )

        stats = compute_vault_stats(self.storage, days=7, end_date="2026-12-18")
        self.assertEqual(stats.total_notes, 2)
        self.assertEqual(stats.total_snippets, 3)
        self.assertEqual(stats.total_items, 5)
        self.assertEqual(stats.notes_in_window, 1)
        self.assertEqual(stats.snippets_in_window, 2)
        self.assertEqual(stats.untagged_notes, 1)
        self.assertEqual(stats.untagged_snippets, 1)
        self.assertEqual(stats.distinct_languages, 2)
        self.assertEqual(stats.distinct_tags, 3)
        self.assertEqual(stats.languages[0].language, "python")
        self.assertEqual(stats.languages[0].snippets, 2)
        self.assertEqual(stats.languages[0].share_pct, 66.7)
        self.assertEqual(stats.to_dict()["languages"][1]["language"], "bash")

        with self.assertRaises(ValueError):
            compute_vault_stats(self.storage, days=0)
        with self.assertRaises(ValueError):
            compute_vault_stats(self.storage, days=366)


if __name__ == "__main__":
    unittest.main()
