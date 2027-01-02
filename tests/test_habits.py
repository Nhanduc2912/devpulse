"""Unit tests for DevPulse habit tracking and streak calculations."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from devpulse.storage import Storage


class StorageHabitTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.storage = Storage(Path(self.tmp_dir.name) / "habits.db")

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_add_get_list_and_delete_habits(self) -> None:
        h1 = self.storage.add_habit("Daily coding", target_per_week=7)
        h2 = self.storage.add_habit("Read tech docs", target_per_week=5)

        habits = self.storage.list_habits()
        self.assertEqual([h.id for h in habits], [h1.id, h2.id])
        self.assertEqual(h2.target_per_week, 5)

        fetched = self.storage.get_habit(h1.id)
        self.assertIsNotNone(fetched)
        assert fetched is not None
        self.assertEqual(fetched.name, "Daily coding")

        self.storage.check_habit(h1.id, on_date="2026-12-18")
        self.assertTrue(self.storage.delete_habit(h1.id))
        self.assertFalse(self.storage.delete_habit(h1.id))
        self.assertEqual(self.storage.list_habit_logs(h1.id), [])

    def test_habit_validation_and_duplicate_name_raise(self) -> None:
        with self.assertRaises(ValueError):
            self.storage.add_habit("   ")
        with self.assertRaises(ValueError):
            self.storage.add_habit("Bad target", target_per_week=0)
        with self.assertRaises(ValueError):
            self.storage.add_habit("Bad target", target_per_week=8)

        self.storage.add_habit("Code Review")
        with self.assertRaises(ValueError):
            self.storage.add_habit("code review")

    def test_check_habit_is_idempotent_per_date(self) -> None:
        habit = self.storage.add_habit("Write tests")
        created1, day1 = self.storage.check_habit(habit.id, on_date="2026-12-18")
        created2, day2 = self.storage.check_habit(habit.id, on_date="2026-12-18")
        self.assertTrue(created1)
        self.assertFalse(created2)
        self.assertEqual(day1, "2026-12-18")
        self.assertEqual(day2, "2026-12-18")
        self.assertEqual(len(self.storage.list_habit_logs(habit.id)), 1)

        with self.assertRaises(ValueError):
            self.storage.check_habit(999, on_date="2026-12-18")
        with self.assertRaises(ValueError):
            self.storage.check_habit(habit.id, on_date="2026-99-99")

    def test_streak_calculations(self) -> None:
        habit = self.storage.add_habit("Commit code")
        # Previous 4-day streak (Dec 10..13), gap on Dec 14, active 3-day streak (Dec 15..17)
        for day in (
            "2026-12-10",
            "2026-12-11",
            "2026-12-12",
            "2026-12-13",
            "2026-12-15",
            "2026-12-16",
            "2026-12-17",
        ):
            self.storage.check_habit(habit.id, on_date=day)

        # As of Dec 18 (not yet checked in today): yesterday streak of 3 is still active
        streak_dec18 = self.storage.get_habit_streak(habit.id, as_of="2026-12-18")
        self.assertEqual(streak_dec18.current_streak, 3)
        self.assertEqual(streak_dec18.longest_streak, 4)
        self.assertEqual(streak_dec18.total_checkins, 7)
        self.assertFalse(streak_dec18.checked_today)
        self.assertEqual(streak_dec18.last_checked_date, "2026-12-17")

        # As of Dec 19 without new check-in: current streak drops to 0
        streak_dec19 = self.storage.get_habit_streak(habit.id, as_of="2026-12-19")
        self.assertEqual(streak_dec19.current_streak, 0)
        self.assertEqual(streak_dec19.longest_streak, 4)

        # Check in on Dec 18 -> current streak becomes 4
        self.storage.check_habit(habit.id, on_date="2026-12-18")
        all_streaks = self.storage.list_habit_streaks(as_of="2026-12-18")
        self.assertEqual(len(all_streaks), 1)
        self.assertEqual(all_streaks[0].current_streak, 4)
        self.assertTrue(all_streaks[0].checked_today)
        self.assertEqual(all_streaks[0].weekly_checkins, 6)

    def test_uncheck_habit_updates_streak_and_validates(self) -> None:
        habit = self.storage.add_habit("Review PRs", target_per_week=5)
        self.storage.check_habit(habit.id, on_date="2026-12-17")
        self.storage.check_habit(habit.id, on_date="2026-12-18")

        removed, day = self.storage.uncheck_habit(habit.id, on_date="2026-12-18")
        self.assertTrue(removed)
        self.assertEqual(day, "2026-12-18")
        removed_again, _ = self.storage.uncheck_habit(habit.id, on_date="2026-12-18")
        self.assertFalse(removed_again)

        streak = self.storage.get_habit_streak(habit.id, as_of="2026-12-18")
        self.assertEqual(streak.current_streak, 1)
        self.assertEqual(streak.weekly_checkins, 1)
        self.assertFalse(streak.checked_today)

        with self.assertRaises(ValueError):
            self.storage.uncheck_habit(999, on_date="2026-12-18")
        with self.assertRaises(ValueError):
            self.storage.uncheck_habit(habit.id, on_date="bad-date")

    def test_update_habit_and_validation(self) -> None:
        h1 = self.storage.add_habit("Daily coding", target_per_week=5)
        self.storage.add_habit("Write docs", target_per_week=3)

        updated = self.storage.update_habit(
            h1.id, name="Focused coding", target_per_week=6
        )
        self.assertIsNotNone(updated)
        assert updated is not None
        self.assertEqual(updated.name, "Focused coding")
        self.assertEqual(updated.target_per_week, 6)

        self.assertIsNone(self.storage.update_habit(9999, name="Ghost"))
        with self.assertRaises(ValueError):
            self.storage.update_habit(h1.id, name="   ")
        with self.assertRaises(ValueError):
            self.storage.update_habit(h1.id, target_per_week=0)
        with self.assertRaises(ValueError):
            self.storage.update_habit(h1.id, target_per_week=8)
        with self.assertRaises(ValueError):
            self.storage.update_habit(h1.id, name="write docs")

    def test_list_habit_logs_limit_and_validation(self) -> None:
        h = self.storage.add_habit("Daily code")
        self.storage.check_habit(h.id, on_date="2026-12-16")
        self.storage.check_habit(h.id, on_date="2026-12-17")
        self.storage.check_habit(h.id, on_date="2026-12-18")

        recent = self.storage.list_habit_logs(habit_id=h.id, limit=2)
        self.assertEqual([log.logged_date for log in recent], ["2026-12-18", "2026-12-17"])

        with self.assertRaises(ValueError):
            self.storage.list_habit_logs(habit_id=h.id, limit=0)
        with self.assertRaises(ValueError):
            self.storage.list_habit_logs(habit_id=h.id, limit=-3)

        ranged = self.storage.list_habit_logs(
            habit_id=h.id, since="2026-12-17", until="2026-12-18"
        )
        self.assertEqual([log.logged_date for log in ranged], ["2026-12-18", "2026-12-17"])
        with self.assertRaises(ValueError):
            self.storage.list_habit_logs(habit_id=h.id, since="2026-12-19", until="2026-12-17")
        with self.assertRaises(ValueError):
            self.storage.list_habit_logs(habit_id=h.id, until="invalid")

    def test_list_habit_streaks_pending_only(self) -> None:
        h1 = self.storage.add_habit("Checked habit")
        h2 = self.storage.add_habit("Pending habit")
        self.storage.check_habit(h1.id, on_date="2026-12-20")

        pending = self.storage.list_habit_streaks(as_of="2026-12-20", pending_only=True)
        self.assertEqual([item.habit.id for item in pending], [h2.id])
        self.assertEqual(
            len(self.storage.list_habit_streaks(as_of="2026-12-20", pending_only=False)),
            2,
        )

    def test_check_all_habits(self) -> None:
        empty_count, _ = self.storage.check_all_habits(on_date="2026-12-20")
        self.assertEqual(empty_count, 0)

        h1 = self.storage.add_habit("Habit A")
        self.storage.add_habit("Habit B")
        self.storage.check_habit(h1.id, on_date="2026-12-20")

        checked, check_date = self.storage.check_all_habits(on_date="2026-12-20")
        self.assertEqual(checked, 1)
        self.assertEqual(check_date, "2026-12-20")

        checked_again, _ = self.storage.check_all_habits(on_date="2026-12-20")
        self.assertEqual(checked_again, 0)
        self.assertEqual(
            self.storage.list_habit_streaks(as_of="2026-12-20", pending_only=True),
            [],
        )

        with self.assertRaises(ValueError):
            self.storage.check_all_habits(on_date="bad-date")

    def test_uncheck_all_and_habit_search_sort(self) -> None:
        h1 = self.storage.add_habit("Zeta reading", target_per_week=3)
        h2 = self.storage.add_habit("Alpha coding", target_per_week=7)
        h3 = self.storage.add_habit("Beta coding", target_per_week=5)

        self.storage.check_habit(h1.id, on_date="2026-12-20")
        self.storage.check_habit(h2.id, on_date="2026-12-19")
        self.storage.check_habit(h2.id, on_date="2026-12-20")

        self.assertEqual(
            [h.name for h in self.storage.list_habits(sort_by="name")],
            ["Alpha coding", "Beta coding", "Zeta reading"],
        )
        self.assertEqual(
            [h.name for h in self.storage.list_habits(sort_by="target")],
            ["Alpha coding", "Beta coding", "Zeta reading"],
        )
        self.assertEqual(
            [h.id for h in self.storage.list_habits(search="coding", sort_by="newest")],
            [h3.id, h2.id],
        )
        streaks = self.storage.list_habit_streaks(
            as_of="2026-12-20", search="coding", sort_by="streak"
        )
        self.assertEqual([s.habit.id for s in streaks], [h2.id, h3.id])

        removed, check_date = self.storage.uncheck_all_habits(on_date="2026-12-20")
        self.assertEqual(removed, 2)
        self.assertEqual(check_date, "2026-12-20")
        self.assertEqual(self.storage.uncheck_all_habits(on_date="2026-12-20")[0], 0)

        with self.assertRaises(ValueError):
            self.storage.list_habits(sort_by="invalid")
        with self.assertRaises(ValueError):
            self.storage.uncheck_all_habits(on_date="bad-date")


if __name__ == "__main__":
    unittest.main()
