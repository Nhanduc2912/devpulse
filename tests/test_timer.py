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

    def test_invalid_session_inputs_raise(self) -> None:
        with self.assertRaises(ValueError):
            self.storage.start_timer("   ")
        with self.assertRaises(ValueError):
            self.storage.start_timer("Valid", duration_minutes=0)
        with self.assertRaises(ValueError):
            self.storage.start_timer("Linked", task_id=999)


if __name__ == "__main__":
    unittest.main()
