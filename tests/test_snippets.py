"""Unit tests for DevPulse code snippet vault storage."""

from __future__ import annotations

from contextlib import closing
import sqlite3
import tempfile
import unittest
from pathlib import Path

from devpulse.storage import Storage


class StorageSnippetTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.storage = Storage(Path(self.tmp_dir.name) / "snippets.db")

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_add_get_list_and_delete_snippets(self) -> None:
        s1 = self.storage.add_snippet(
            "HTTP healthcheck",
            language="Python",
            code="print('ok')",
            tags="http,std",
        )
        s2 = self.storage.add_snippet(
            "Find large files",
            language="bash",
            code="find . -size +10M",
            tags="shell",
        )
        self.assertEqual(s1.language, "python")

        all_snippets = self.storage.list_snippets()
        self.assertEqual([s.id for s in all_snippets], [s2.id, s1.id])

        py_only = self.storage.list_snippets(language="PYTHON")
        self.assertEqual([s.id for s in py_only], [s1.id])

        by_tag = self.storage.list_snippets(tag="shell")
        self.assertEqual([s.id for s in by_tag], [s2.id])

        by_search = self.storage.list_snippets(search="healthcheck")
        self.assertEqual([s.id for s in by_search], [s1.id])

        fetched = self.storage.get_snippet(s1.id)
        self.assertIsNotNone(fetched)
        assert fetched is not None
        self.assertEqual(fetched.code, "print('ok')")

        self.assertTrue(self.storage.delete_snippet(s1.id))
        self.assertIsNone(self.storage.get_snippet(s1.id))
        self.assertFalse(self.storage.delete_snippet(s1.id))

    def test_invalid_snippet_inputs_raise(self) -> None:
        with self.assertRaises(ValueError):
            self.storage.add_snippet("", "python", "x = 1")
        with self.assertRaises(ValueError):
            self.storage.add_snippet("Valid", "   ", "x = 1")
        with self.assertRaises(ValueError):
            self.storage.add_snippet("Valid", "python", "   ")

    def test_update_snippet_and_language_counts(self) -> None:
        s1 = self.storage.add_snippet("Parse JSON", "Python", "json.loads(s)", tags="json")
        self.storage.add_snippet("List files", "Bash", "ls -la")
        self.storage.add_snippet("Dict comp", "python", "{k: v for k, v in items}")

        counts = self.storage.count_snippets_by_language()
        self.assertEqual(counts, [("python", 2), ("bash", 1)])

        updated = self.storage.update_snippet(
            s1.id,
            title="Parse JSON safely",
            language="TypeScript",
            code="JSON.parse(s)",
            tags="ts,json",
        )
        assert updated is not None
        self.assertEqual(updated.title, "Parse JSON safely")
        self.assertEqual(updated.language, "typescript")
        self.assertEqual(updated.code, "JSON.parse(s)")
        self.assertEqual(updated.tags, ("ts", "json"))

        self.assertIsNone(self.storage.update_snippet(999, title="Missing"))
        with self.assertRaises(ValueError):
            self.storage.update_snippet(s1.id, code="   ")

    def test_list_snippets_date_range_filtering(self) -> None:
        s1 = self.storage.add_snippet("Old", "python", "x = 1")
        s2 = self.storage.add_snippet("Recent", "python", "x = 2")
        with closing(sqlite3.connect(self.storage.db_path)) as conn:
            conn.execute(
                "UPDATE snippets SET created_at = '2026-12-05T10:00:00+00:00' WHERE id = ?",
                (s1.id,),
            )
            conn.execute(
                "UPDATE snippets SET created_at = '2026-12-19T10:00:00+00:00' WHERE id = ?",
                (s2.id,),
            )
            conn.commit()

        filtered = self.storage.list_snippets(since="2026-12-10", until="2026-12-20")
        self.assertEqual([s.id for s in filtered], [s2.id])

        with self.assertRaises(ValueError):
            self.storage.list_snippets(since="bad-date")

    def test_list_untagged_snippets_and_validation(self) -> None:
        self.storage.add_snippet("Tagged", "python", "x = 1", tags="util")
        plain = self.storage.add_snippet("Plain", "python", "y = 2")
        cleared = self.storage.add_snippet("Cleared", "bash", "echo hi", tags="tmp")
        self.storage.update_snippet(cleared.id, tags="")

        untagged = self.storage.list_snippets(untagged=True)
        self.assertEqual([s.id for s in untagged], [cleared.id, plain.id])

        with self.assertRaises(ValueError):
            self.storage.list_snippets(tag="util", untagged=True)

    def test_list_snippets_sorting(self) -> None:
        s1 = self.storage.add_snippet("Zebra", "python", "z = 1")
        s2 = self.storage.add_snippet("Alpha", "rust", "let a = 1;")
        s3 = self.storage.add_snippet("Beta", "bash", "echo beta")

        self.assertEqual(
            [s.id for s in self.storage.list_snippets(sort_by="oldest")],
            [s1.id, s2.id, s3.id],
        )
        self.assertEqual(
            [s.id for s in self.storage.list_snippets(sort_by="title")],
            [s2.id, s3.id, s1.id],
        )
        self.assertEqual(
            [s.id for s in self.storage.list_snippets(sort_by="language")],
            [s3.id, s1.id, s2.id],
        )
        with self.assertRaises(ValueError):
            self.storage.list_snippets(sort_by="invalid")


if __name__ == "__main__":
    unittest.main()
