"""Unit tests for DevPulse storage layer."""

from __future__ import annotations

import sqlite3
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

    def test_add_task_with_tags_and_due_date(self) -> None:
        task = self.storage.add_task(
            "Prepare release",
            priority="high",
            tags="Release, backend, release ",
            due_date="2026-12-31",
        )
        self.assertEqual(task.tags, ("release", "backend"))
        self.assertEqual(task.due_date, "2026-12-31")
        listed = self.storage.list_tasks()
        self.assertEqual(listed[0].tags, ("release", "backend"))
        self.assertEqual(listed[0].due_date, "2026-12-31")

    def test_invalid_due_date_raises(self) -> None:
        with self.assertRaises(ValueError):
            self.storage.add_task("Bad date", due_date="2026-02-30")
        with self.assertRaises(ValueError):
            self.storage.add_task("Bad format", due_date="12/31/2026")

    def test_migrates_legacy_tasks_table(self) -> None:
        legacy_db = Path(self.tmp_dir.name) / "legacy.db"
        conn = sqlite3.connect(legacy_db)
        conn.execute(
            """
            CREATE TABLE tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                priority TEXT NOT NULL DEFAULT 'medium',
                status TEXT NOT NULL DEFAULT 'todo',
                created_at TEXT NOT NULL,
                completed_at TEXT
            )
            """
        )
        conn.execute(
            "INSERT INTO tasks (title, created_at) VALUES ('Legacy task', '2026-01-01T00:00:00+00:00')"
        )
        conn.commit()
        conn.close()

        migrated = Storage(legacy_db)
        tasks = migrated.list_tasks()
        self.assertEqual(len(tasks), 1)
        self.assertEqual(tasks[0].tags, ())
        self.assertIsNone(tasks[0].due_date)

    def test_filter_by_tag_and_search(self) -> None:
        self.storage.add_task("Build REST API", tags="api,backend")
        self.storage.add_task("GraphQL gateway", tags="graphql-api")
        self.storage.add_task("Write README", tags="docs")

        api_tasks = self.storage.list_tasks(tag="API")
        self.assertEqual([t.title for t in api_tasks], ["Build REST API"])

        search_tasks = self.storage.list_tasks(search="gateway")
        self.assertEqual([t.title for t in search_tasks], ["GraphQL gateway"])

    def test_sort_by_priority_and_due_date(self) -> None:
        self.storage.add_task("Low undated", priority="low")
        self.storage.add_task("Medium late", priority="medium", due_date="2026-12-30")
        self.storage.add_task("High early", priority="high", due_date="2026-12-20")

        by_priority = self.storage.list_tasks(sort_by="priority")
        self.assertEqual(
            [t.priority for t in by_priority],
            ["high", "medium", "low"],
        )

        by_due = self.storage.list_tasks(sort_by="due")
        self.assertEqual(
            [t.title for t in by_due],
            ["High early", "Medium late", "Low undated"],
        )

        with self.assertRaises(ValueError):
            self.storage.list_tasks(sort_by="unknown")

    def test_get_task_and_tag_edge_cases(self) -> None:
        self.assertIsNone(self.storage.get_task(999))
        task = self.storage.add_task(
            "Clean tags",
            tags=["  API ", "", "cli", "api"],
            due_date="   ",
        )
        fetched = self.storage.get_task(task.id)
        self.assertIsNotNone(fetched)
        assert fetched is not None
        self.assertEqual(fetched.tags, ("api", "cli"))
        self.assertIsNone(fetched.due_date)

    def test_reopen_completed_task(self) -> None:
        task = self.storage.add_task("Toggle status")
        self.assertFalse(self.storage.reopen_task(task.id))
        self.assertTrue(self.storage.complete_task(task.id))
        self.assertTrue(self.storage.reopen_task(task.id))
        reopened = self.storage.get_task(task.id)
        self.assertIsNotNone(reopened)
        assert reopened is not None
        self.assertEqual(reopened.status, "todo")
        self.assertIsNone(reopened.completed_at)

    def test_list_overdue_tasks(self) -> None:
        overdue = self.storage.add_task("Overdue fix", due_date="2026-12-10")
        self.storage.add_task("Due today", due_date="2026-12-20")
        self.storage.add_task("Future task", due_date="2026-12-25")
        self.storage.add_task("Undated task")
        done_old = self.storage.add_task("Done old", due_date="2026-12-01")
        self.storage.complete_task(done_old.id)

        items = self.storage.list_tasks(overdue=True, as_of="2026-12-20")
        self.assertEqual([t.id for t in items], [overdue.id])
        self.assertEqual(
            self.storage.list_tasks(status="done", overdue=True, as_of="2026-12-20"),
            [],
        )

    def test_update_task_fields_and_validation(self) -> None:
        task = self.storage.add_task(
            "Initial title", priority="low", tags="draft", due_date="2026-12-20"
        )
        updated = self.storage.update_task(
            task.id,
            title="Refined title",
            priority="high",
            tags="api,release",
            due_date=None,
        )
        self.assertIsNotNone(updated)
        assert updated is not None
        self.assertEqual(updated.title, "Refined title")
        self.assertEqual(updated.priority, "high")
        self.assertEqual(updated.tags, ("api", "release"))
        self.assertIsNone(updated.due_date)

        # Partial update keeps unmodified fields
        partial = self.storage.update_task(task.id, due_date="2026-12-31")
        assert partial is not None
        self.assertEqual(partial.title, "Refined title")
        self.assertEqual(partial.due_date, "2026-12-31")

        self.assertIsNone(self.storage.update_task(999, title="Missing"))
        with self.assertRaises(ValueError):
            self.storage.update_task(task.id, title="   ")
        with self.assertRaises(ValueError):
            self.storage.update_task(task.id, priority="urgent")

    def test_count_tags_across_entities(self) -> None:
        self.storage.add_task("API task", tags="api,backend")
        self.storage.add_note("Arch note", body="Details", tags="api,arch")
        self.storage.add_snippet("Helper", language="python", code="pass", tags="python,api")

        self.assertEqual(
            self.storage.count_tags(),
            [("api", 3), ("arch", 1), ("backend", 1), ("python", 1)],
        )
        self.assertEqual(
            self.storage.count_tags("tasks"),
            [("api", 1), ("backend", 1)],
        )
        self.assertEqual(
            self.storage.count_tags("notes"),
            [("api", 1), ("arch", 1)],
        )
        self.assertEqual(
            self.storage.count_tags("snippets"),
            [("api", 1), ("python", 1)],
        )
        with self.assertRaises(ValueError):
            self.storage.count_tags("habits")

    def test_filter_tasks_by_priority(self) -> None:
        self.storage.add_task("Low task", priority="low")
        self.storage.add_task("High task", priority="high")
        self.storage.add_task("Medium task", priority="medium")

        high = self.storage.list_tasks(priority="high")
        self.assertEqual([t.title for t in high], ["High task"])

        low = self.storage.list_tasks(priority="low", status="todo")
        self.assertEqual([t.title for t in low], ["Low task"])

        with self.assertRaises(ValueError):
            self.storage.list_tasks(priority="urgent")

    def test_list_tasks_due_within_and_validation(self) -> None:
        self.storage.add_task("Overdue", due_date="2026-12-19")
        due_today = self.storage.add_task("Due today", due_date="2026-12-20")
        due_soon = self.storage.add_task("Due in 5d", due_date="2026-12-25")
        self.storage.add_task("Due later", due_date="2026-12-30")
        done_soon = self.storage.add_task("Done soon", due_date="2026-12-22")
        self.storage.complete_task(done_soon.id)

        upcoming = self.storage.list_tasks(due_within=7, as_of="2026-12-20", sort_by="due")
        self.assertEqual([t.id for t in upcoming], [due_today.id, due_soon.id])
        self.assertEqual(
            [t.id for t in self.storage.list_tasks(due_within=0, as_of="2026-12-20")],
            [due_today.id],
        )

        with self.assertRaises(ValueError):
            self.storage.list_tasks(due_within=-1)
        with self.assertRaises(ValueError):
            self.storage.list_tasks(overdue=True, due_within=7)

    def test_clear_completed_tasks(self) -> None:
        t1 = self.storage.add_task("Keep me")
        t2 = self.storage.add_task("Finish me")
        t3 = self.storage.add_task("Finish me too")
        self.storage.complete_task(t2.id)
        self.storage.complete_task(t3.id)

        removed = self.storage.clear_completed_tasks()
        self.assertEqual(removed, 2)
        self.assertEqual([t.id for t in self.storage.list_tasks()], [t1.id])
        self.assertEqual(self.storage.clear_completed_tasks(), 0)

    def test_search_workspace(self) -> None:
        self.storage.add_task("Cache invalidation", tags="redis")
        self.storage.add_task("Unrelated chore")
        self.storage.add_note("Redis notes", body="Use TTLs", tags="cache")
        self.storage.add_snippet("Redis client", language="python", code="import redis")
        self.storage.add_habit("Review cache metrics")

        results = self.storage.search_workspace("redis")
        self.assertEqual(len(results["tasks"]), 1)
        self.assertEqual(len(results["notes"]), 1)
        self.assertEqual(len(results["snippets"]), 1)
        self.assertEqual(results["habits"], [])

        cache_results = self.storage.search_workspace("CACHE")
        self.assertEqual(len(cache_results["tasks"]), 1)
        self.assertEqual(len(cache_results["notes"]), 1)
        self.assertEqual(len(cache_results["habits"]), 1)

        notes_only = self.storage.search_workspace("redis", entity="notes")
        self.assertEqual(notes_only["tasks"], [])
        self.assertEqual(len(notes_only["notes"]), 1)
        self.assertEqual(notes_only["snippets"], [])
        self.assertEqual(notes_only["habits"], [])

        habits_only = self.storage.search_workspace("cache", entity="habits")
        self.assertEqual(habits_only["tasks"], [])
        self.assertEqual(len(habits_only["habits"]), 1)

        with self.assertRaises(ValueError):
            self.storage.search_workspace("   ")
        with self.assertRaises(ValueError):
            self.storage.search_workspace("redis", entity="unknown")

    def test_resolve_date_helper(self) -> None:
        from datetime import date, datetime, timezone

        self.assertEqual(Storage.resolve_date("2026-12-25"), date(2026, 12, 25))
        self.assertEqual(Storage.resolve_date("  "), datetime.now(timezone.utc).date())
        self.assertEqual(Storage.resolve_date(None), datetime.now(timezone.utc).date())
        with self.assertRaises(ValueError):
            Storage.resolve_date("2026-13-01", field_name="target date")

    def test_rename_tag_across_entities(self) -> None:
        t1 = self.storage.add_task("API v1", tags="old-tag,backend")
        t2 = self.storage.add_task("API v2", tags="old-tag,new-tag")
        n1 = self.storage.add_note("Memo", tags="old-tag,docs")
        s1 = self.storage.add_snippet(
            "Fn", language="python", code="pass", tags="old-tag"
        )

        counts = self.storage.rename_tag("OLD-TAG", "new-tag")
        self.assertEqual(counts, {"tasks": 2, "notes": 1, "snippets": 1, "total": 4})

        updated_t1 = self.storage.get_task(t1.id)
        updated_t2 = self.storage.get_task(t2.id)
        updated_n1 = self.storage.get_note(n1.id)
        updated_s1 = self.storage.get_snippet(s1.id)
        assert updated_t1 and updated_t2 and updated_n1 and updated_s1
        self.assertEqual(updated_t1.tags, ("new-tag", "backend"))
        self.assertEqual(updated_t2.tags, ("new-tag",))
        self.assertEqual(updated_n1.tags, ("new-tag", "docs"))
        self.assertEqual(updated_s1.tags, ("new-tag",))

        missing = self.storage.rename_tag("missing-tag", "other")
        self.assertEqual(missing["total"], 0)

        with self.assertRaises(ValueError):
            self.storage.rename_tag(" ", "new")
        with self.assertRaises(ValueError):
            self.storage.rename_tag("a,b", "c")
        with self.assertRaises(ValueError):
            self.storage.rename_tag("same", "SAME")

    def test_remove_tag_across_entities(self) -> None:
        t1 = self.storage.add_task("Cleanup", tags="legacy,api")
        n1 = self.storage.add_note("Audit", tags="legacy")
        s1 = self.storage.add_snippet("Old", language="python", code="pass", tags="legacy,util")

        counts = self.storage.remove_tag("LEGACY")
        self.assertEqual(counts, {"tasks": 1, "notes": 1, "snippets": 1, "total": 3})

        updated_t1 = self.storage.get_task(t1.id)
        updated_n1 = self.storage.get_note(n1.id)
        updated_s1 = self.storage.get_snippet(s1.id)
        assert updated_t1 and updated_n1 and updated_s1
        self.assertEqual(updated_t1.tags, ("api",))
        self.assertEqual(updated_n1.tags, ())
        self.assertEqual(updated_s1.tags, ("util",))

        self.assertEqual(self.storage.remove_tag("missing")["total"], 0)
        with self.assertRaises(ValueError):
            self.storage.remove_tag("  ")
        with self.assertRaises(ValueError):
            self.storage.remove_tag("a,b")

    def test_list_untagged_tasks_and_validation(self) -> None:
        self.storage.add_task("Tagged task", tags="api")
        plain = self.storage.add_task("Plain task")
        cleared = self.storage.add_task("Cleared task", tags="temp")
        self.storage.update_task(cleared.id, tags="")

        untagged = self.storage.list_tasks(untagged=True)
        self.assertEqual([t.id for t in untagged], [cleared.id, plain.id])

        with self.assertRaises(ValueError):
            self.storage.list_tasks(tag="api", untagged=True)

    def test_list_tasks_date_range_filtering(self) -> None:
        t1 = self.storage.add_task("Early task")
        t2 = self.storage.add_task("Window task")
        with self.storage._connect() as conn:
            conn.execute(
                "UPDATE tasks SET created_at = '2026-12-01T10:00:00+00:00' WHERE id = ?",
                (t1.id,),
            )
            conn.execute(
                "UPDATE tasks SET created_at = '2026-12-18T10:00:00+00:00' WHERE id = ?",
                (t2.id,),
            )

        filtered = self.storage.list_tasks(since="2026-12-10", until="2026-12-20")
        self.assertEqual([t.id for t in filtered], [t2.id])

        with self.assertRaises(ValueError):
            self.storage.list_tasks(since="2026-12-20", until="2026-12-10")

    def test_list_tasks_no_due_oldest_sort_and_clear_done_before(self) -> None:
        t1 = self.storage.add_task("No due one")
        t2 = self.storage.add_task("Dated task", due_date="2026-12-31")
        t3 = self.storage.add_task("No due two")

        no_due = self.storage.list_tasks(no_due=True, sort_by="oldest")
        self.assertEqual([t.id for t in no_due], [t1.id, t3.id])

        with self.assertRaises(ValueError):
            self.storage.list_tasks(no_due=True, overdue=True)
        with self.assertRaises(ValueError):
            self.storage.list_tasks(no_due=True, due_within=7)

        self.storage.complete_task(t1.id)
        self.storage.complete_task(t2.id)
        with self.storage._connect() as conn:
            conn.execute(
                "UPDATE tasks SET completed_at = '2026-12-01T10:00:00+00:00' WHERE id = ?",
                (t1.id,),
            )
            conn.execute(
                "UPDATE tasks SET completed_at = '2026-12-20T10:00:00+00:00' WHERE id = ?",
                (t2.id,),
            )

        removed = self.storage.clear_completed_tasks(before="2026-12-10")
        self.assertEqual(removed, 1)
        remaining_ids = [t.id for t in self.storage.list_tasks(sort_by="oldest")]
        self.assertEqual(remaining_ids, [t2.id, t3.id])

        with self.assertRaises(ValueError):
            self.storage.clear_completed_tasks(before="invalid-date")

    def test_list_tasks_due_today_and_stale_filters(self) -> None:
        stale_open = self.storage.add_task("Old open", due_date="2026-12-20")
        fresh_due_today = self.storage.add_task("Fresh due today", due_date="2026-12-20")
        done_today = self.storage.add_task("Done today", due_date="2026-12-20")
        self.storage.complete_task(done_today.id)
        self.storage.add_task("Later task", due_date="2026-12-25")

        with self.storage._connect() as conn:
            conn.execute(
                "UPDATE tasks SET created_at = '2026-12-01T09:00:00+00:00' WHERE id = ?",
                (stale_open.id,),
            )
            conn.execute(
                "UPDATE tasks SET created_at = '2026-12-18T09:00:00+00:00' WHERE id = ?",
                (fresh_due_today.id,),
            )

        due_today_items = self.storage.list_tasks(
            due_today=True, as_of="2026-12-20", sort_by="oldest"
        )
        self.assertEqual([t.id for t in due_today_items], [stale_open.id, fresh_due_today.id])

        stale_items = self.storage.list_tasks(stale_days=14, as_of="2026-12-20")
        self.assertEqual([t.id for t in stale_items], [stale_open.id])

        with self.assertRaises(ValueError):
            self.storage.list_tasks(due_today=True, overdue=True)
        with self.assertRaises(ValueError):
            self.storage.list_tasks(due_today=True, no_due=True)
        with self.assertRaises(ValueError):
            self.storage.list_tasks(stale_days=0)
        with self.assertRaises(ValueError):
            self.storage.list_tasks(stale_days=14, status="done")

    def test_list_tasks_completed_date_filters_and_sort(self) -> None:
        t1 = self.storage.add_task("Early finish")
        t2 = self.storage.add_task("Later finish")
        t3 = self.storage.add_task("Still open")
        self.storage.complete_task(t1.id)
        self.storage.complete_task(t2.id)
        with self.storage._connect() as conn:
            conn.execute(
                "UPDATE tasks SET completed_at = '2026-12-05T10:00:00+00:00' WHERE id = ?",
                (t1.id,),
            )
            conn.execute(
                "UPDATE tasks SET completed_at = '2026-12-20T15:00:00+00:00' WHERE id = ?",
                (t2.id,),
            )

        sorted_tasks = self.storage.list_tasks(sort_by="completed")
        self.assertEqual([t.id for t in sorted_tasks], [t2.id, t1.id, t3.id])

        filtered = self.storage.list_tasks(
            completed_since="2026-12-10", completed_until="2026-12-25"
        )
        self.assertEqual([t.id for t in filtered], [t2.id])

        with self.assertRaises(ValueError):
            self.storage.list_tasks(completed_since="2026-12-10", status="todo")
        with self.assertRaises(ValueError):
            self.storage.list_tasks(completed_since="2026-12-20", completed_until="2026-12-10")
        with self.assertRaises(ValueError):
            self.storage.list_tasks(completed_since="not-a-date")

    def test_list_tasks_sort_by_title(self) -> None:
        t1 = self.storage.add_task("Zebra task")
        t2 = self.storage.add_task("alpha task")
        t3 = self.storage.add_task("Middle task")

        sorted_tasks = self.storage.list_tasks(sort_by="title")
        self.assertEqual([t.id for t in sorted_tasks], [t2.id, t3.id, t1.id])


if __name__ == "__main__":
    unittest.main()
