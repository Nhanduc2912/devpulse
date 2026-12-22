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


if __name__ == "__main__":
    unittest.main()
