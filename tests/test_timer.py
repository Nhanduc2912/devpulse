"""Unit tests for DevPulse focus timer and session storage."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from devpulse.storage import Storage


class StorageTimerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.storage = Storage(Path(self.tmp_dir.name) / "timer.db")

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_start_and_stop_timer(self) -> None:
        task = self.storage.add_task("Implement auth")
        started = self.storage.start_timer("Deep work", duration_minutes=25, task_id=task.id)
        self.assertEqual(started.status, "running")
        self.assertEqual(started.task_id, task.id)
        self.assertIsNotNone(self.storage.get_active_session())

        with self.assertRaises(ValueError):
            self.storage.start_timer("Second timer")

        stopped = self.storage.stop_timer(completed=True)
        self.assertIsNotNone(stopped)
        assert stopped is not None
        self.assertEqual(stopped.status, "completed")
        self.assertIsNotNone(stopped.ended_at)
        self.assertIsNone(self.storage.get_active_session())

    def test_stop_timer_when_none_running(self) -> None:
        self.assertIsNone(self.storage.stop_timer())

    def test_log_and_list_sessions(self) -> None:
        s1 = self.storage.log_session("Code review", duration_minutes=30)
        s2 = self.storage.log_session("Debugging", duration_minutes=15)
        sessions = self.storage.list_sessions(limit=10)
        self.assertEqual([s.id for s in sessions], [s2.id, s1.id])
        self.assertEqual(sessions[0].status, "completed")
        fetched = self.storage.get_session(s1.id)
        self.assertIsNotNone(fetched)
        assert fetched is not None
        self.assertEqual(fetched.label, "Code review")
        self.assertIsNone(self.storage.get_session(9999))

    def test_invalid_session_inputs_raise(self) -> None:
        with self.assertRaises(ValueError):
            self.storage.start_timer("   ")
        with self.assertRaises(ValueError):
            self.storage.start_timer("Valid", duration_minutes=0)
        with self.assertRaises(ValueError):
            self.storage.start_timer("Linked", task_id=999)

    def test_filter_and_delete_sessions(self) -> None:
        task = self.storage.add_task("API work")
        s1 = self.storage.log_session("Code review", duration_minutes=20, task_id=task.id)
        self.storage.start_timer("Aborted run", duration_minutes=15)
        s2 = self.storage.stop_timer(completed=False)
        assert s2 is not None

        completed = self.storage.list_sessions(status="completed")
        self.assertEqual([s.id for s in completed], [s1.id])

        linked = self.storage.list_sessions(task_id=task.id)
        self.assertEqual([s.id for s in linked], [s1.id])

        unlinked_session = self.storage.log_session("Solo sprint", duration_minutes=10)
        unlinked = self.storage.list_sessions(unlinked=True)
        self.assertEqual([s.id for s in unlinked], [unlinked_session.id, s2.id])
        with self.assertRaises(ValueError):
            self.storage.list_sessions(task_id=task.id, unlinked=True)
        self.storage.delete_session(unlinked_session.id)

        searched = self.storage.list_sessions(search="REVIEW")
        self.assertEqual([s.id for s in searched], [s1.id])

        with self.assertRaises(ValueError):
            self.storage.list_sessions(status="unknown")

        self.assertTrue(self.storage.delete_session(s2.id))
        self.assertFalse(self.storage.delete_session(s2.id))
        self.assertEqual([s.id for s in self.storage.list_sessions()], [s1.id])

    def test_update_session_and_validation(self) -> None:
        task = self.storage.add_task("Backend task")
        session = self.storage.log_session("Initial sprint", duration_minutes=20)

        updated = self.storage.update_session(
            session.id, label="Refined sprint", duration_minutes=35, task_id=task.id
        )
        self.assertIsNotNone(updated)
        assert updated is not None
        self.assertEqual(updated.label, "Refined sprint")
        self.assertEqual(updated.duration_minutes, 35)
        self.assertEqual(updated.task_id, task.id)

        unlinked = self.storage.update_session(session.id, task_id=None)
        assert unlinked is not None
        self.assertIsNone(unlinked.task_id)

        self.assertIsNone(self.storage.update_session(9999, label="Missing"))
        with self.assertRaises(ValueError):
            self.storage.update_session(session.id, label="   ")
        with self.assertRaises(ValueError):
            self.storage.update_session(session.id, duration_minutes=0)
        with self.assertRaises(ValueError):
            self.storage.update_session(session.id, task_id=9999)

    def test_list_sessions_date_range_filtering(self) -> None:
        import sqlite3

        s1 = self.storage.log_session("Day 1", duration_minutes=20)
        s2 = self.storage.log_session("Day 2", duration_minutes=25)
        s3 = self.storage.log_session("Day 3", duration_minutes=30)

        conn = sqlite3.connect(self.storage.db_path)
        conn.execute(
            "UPDATE focus_sessions SET started_at = '2026-12-10T10:00:00+00:00', "
            "ended_at = '2026-12-10T10:20:00+00:00' WHERE id = ?",
            (s1.id,),
        )
        conn.execute(
            "UPDATE focus_sessions SET started_at = '2026-12-15T10:00:00+00:00', "
            "ended_at = '2026-12-15T10:25:00+00:00' WHERE id = ?",
            (s2.id,),
        )
        conn.execute(
            "UPDATE focus_sessions SET started_at = '2026-12-20T10:00:00+00:00', "
            "ended_at = '2026-12-20T10:30:00+00:00' WHERE id = ?",
            (s3.id,),
        )
        conn.commit()
        conn.close()

        mid = self.storage.list_sessions(since="2026-12-12", until="2026-12-18")
        self.assertEqual([s.id for s in mid], [s2.id])

        with self.assertRaises(ValueError):
            self.storage.list_sessions(since="2026-12-20", until="2026-12-10")
        with self.assertRaises(ValueError):
            self.storage.list_sessions(since="bad-date")

    def test_log_session_on_date_and_clear_stopped(self) -> None:
        dated = self.storage.log_session(
            "Backdated sprint", duration_minutes=45, on_date="2026-12-15"
        )
        self.assertEqual(dated.started_at, "2026-12-15T12:00:00+00:00")
        self.assertEqual(dated.ended_at, "2026-12-15T12:00:00+00:00")

        with self.assertRaises(ValueError):
            self.storage.log_session("Bad date", duration_minutes=20, on_date="2026-99-01")

        self.storage.start_timer("Stopped run", duration_minutes=15)
        self.storage.stop_timer(completed=False)
        self.storage.start_timer("Active run", duration_minutes=25)

        removed = self.storage.clear_stopped_sessions()
        self.assertEqual(removed, 1)
        self.assertEqual(self.storage.clear_stopped_sessions(), 0)
        remaining = self.storage.list_sessions(limit=10)
        self.assertEqual([s.id for s in remaining], [3, dated.id])

    def test_list_sessions_sorting(self) -> None:
        s1 = self.storage.log_session("Short sprint", duration_minutes=15)
        s2 = self.storage.log_session("Long sprint", duration_minutes=50)
        s3 = self.storage.log_session("Medium sprint", duration_minutes=25)

        self.assertEqual(
            [s.id for s in self.storage.list_sessions(sort_by="oldest")],
            [s1.id, s2.id, s3.id],
        )
        self.assertEqual(
            [s.id for s in self.storage.list_sessions(sort_by="longest")],
            [s2.id, s3.id, s1.id],
        )
        with self.assertRaises(ValueError):
            self.storage.list_sessions(sort_by="shortest")

    def test_list_sessions_min_minutes_filter(self) -> None:
        self.storage.log_session("Quick check", duration_minutes=10)
        s2 = self.storage.log_session("Standard focus", duration_minutes=25)
        s3 = self.storage.log_session("Deep work", duration_minutes=50)

        filtered = self.storage.list_sessions(min_minutes=25, sort_by="oldest")
        self.assertEqual([s.id for s in filtered], [s2.id, s3.id])

        with self.assertRaises(ValueError):
            self.storage.list_sessions(min_minutes=0)
        with self.assertRaises(ValueError):
            self.storage.list_sessions(min_minutes=-5)

    def test_list_sessions_max_minutes_filter(self) -> None:
        s1 = self.storage.log_session("Quick check", duration_minutes=10)
        s2 = self.storage.log_session("Standard focus", duration_minutes=25)
        self.storage.log_session("Deep work", duration_minutes=50)

        capped = self.storage.list_sessions(max_minutes=25, sort_by="oldest")
        self.assertEqual([s.id for s in capped], [s1.id, s2.id])

        ranged = self.storage.list_sessions(min_minutes=15, max_minutes=30)
        self.assertEqual([s.id for s in ranged], [s2.id])

        with self.assertRaises(ValueError):
            self.storage.list_sessions(max_minutes=0)
        with self.assertRaises(ValueError):
            self.storage.list_sessions(min_minutes=30, max_minutes=15)


if __name__ == "__main__":
    unittest.main()
