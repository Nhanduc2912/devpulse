"""Unit tests for DevPulse storage layer."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from devpulse.storage import Storage


class StorageTaskTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.storage = Storage(Path(self.tmp_dir.name) / "test.db")

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_add_and_list_tasks(self) -> None:
        t1 = self.storage.add_task("Write unit tests", priority="high")
        t2 = self.storage.add_task("Update docs")
        tasks = self.storage.list_tasks()
        self.assertEqual(len(tasks), 2)
        self.assertEqual(tasks[0].id, t2.id)
        self.assertEqual(tasks[1].priority, "high")
        self.assertEqual(t1.status, "todo")

    def test_empty_title_raises(self) -> None:
        with self.assertRaises(ValueError):
            self.storage.add_task("   ")

    def test_complete_and_filter_tasks(self) -> None:
        task = self.storage.add_task("Ship MVP")
        self.assertTrue(self.storage.complete_task(task.id))
        self.assertFalse(self.storage.complete_task(task.id))
        done = self.storage.list_tasks(status="done")
        todo = self.storage.list_tasks(status="todo")
        self.assertEqual(len(done), 1)
        self.assertEqual(len(todo), 0)

    def test_delete_task(self) -> None:
        task = self.storage.add_task("Temporary item")
        self.assertTrue(self.storage.delete_task(task.id))
        self.assertFalse(self.storage.delete_task(task.id))
        self.assertEqual(self.storage.list_tasks(), [])


if __name__ == "__main__":
    unittest.main()
