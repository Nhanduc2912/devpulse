"""Unit tests for DevPulse code snippet vault storage."""

from __future__ import annotations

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


if __name__ == "__main__":
    unittest.main()
