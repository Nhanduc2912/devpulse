"""Unit tests for DevPulse notes and journal storage."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from devpulse.storage import Storage


class StorageNoteTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.storage = Storage(Path(self.tmp_dir.name) / "notes.db")

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_add_get_list_and_delete_notes(self) -> None:
        n1 = self.storage.add_note(
            "Architecture decision",
            body="Use SQLite for local persistence.",
            tags="arch,sqlite",
        )
        n2 = self.storage.add_note("Standup", body="Shipped focus timer", tags="daily")

        notes = self.storage.list_notes()
        self.assertEqual([n.id for n in notes], [n2.id, n1.id])

        fetched = self.storage.get_note(n1.id)
        self.assertIsNotNone(fetched)
        assert fetched is not None
        self.assertEqual(fetched.title, "Architecture decision")
        self.assertEqual(fetched.tags, ("arch", "sqlite"))

        self.assertTrue(self.storage.delete_note(n1.id))
        self.assertIsNone(self.storage.get_note(n1.id))
        self.assertFalse(self.storage.delete_note(n1.id))

    def test_filter_and_search_notes(self) -> None:
        self.storage.add_note("SQLite tuning", body="Enable WAL mode later", tags="db")
        self.storage.add_note("CLI design", body="Keep subcommands consistent", tags="cli")

        by_tag = self.storage.list_notes(tag="DB")
        self.assertEqual([n.title for n in by_tag], ["SQLite tuning"])

        by_body = self.storage.list_notes(search="consistent")
        self.assertEqual([n.title for n in by_body], ["CLI design"])

    def test_empty_note_title_raises(self) -> None:
        with self.assertRaises(ValueError):
            self.storage.add_note("   ", body="Some body")

    def test_update_note(self) -> None:
        note = self.storage.add_note("Old title", body="Initial body", tags="draft")
        updated = self.storage.update_note(
            note.id,
            title="New title",
            body="Refined body",
            tags="arch,review",
        )
        assert updated is not None
        self.assertEqual(updated.title, "New title")
        self.assertEqual(updated.body, "Refined body")
        self.assertEqual(updated.tags, ("arch", "review"))

        partial = self.storage.update_note(note.id, body="Only body changed")
        assert partial is not None
        self.assertEqual(partial.title, "New title")
        self.assertEqual(partial.body, "Only body changed")

        self.assertIsNone(self.storage.update_note(999, title="Missing"))
        with self.assertRaises(ValueError):
            self.storage.update_note(note.id, title="   ")


if __name__ == "__main__":
    unittest.main()
