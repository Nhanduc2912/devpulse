"""Unit tests for DevPulse formatting and table utilities."""

from __future__ import annotations

import os
import unittest

from devpulse.formatting import colorize, render_table, supports_color, truncate_cell


class FormattingTests(unittest.TestCase):
    def test_colorize_respects_enabled_and_no_color(self) -> None:
        self.assertEqual(colorize("ok", "green", enabled=False), "ok")
        colored = colorize("ok", "green", enabled=True)
        self.assertIn("\033[32m", colored)
        self.assertIn("\033[0m", colored)
        self.assertEqual(colorize("ok", "unknown", enabled=True), "ok")

        prev = os.environ.get("NO_COLOR")
        try:
            os.environ["NO_COLOR"] = "1"
            self.assertFalse(supports_color())
        finally:
            if prev is None:
                os.environ.pop("NO_COLOR", None)
            else:
                os.environ["NO_COLOR"] = prev

    def test_truncate_and_render_table(self) -> None:
        self.assertEqual(truncate_cell("hello\nworld", max_width=20), "hello world")
        self.assertEqual(truncate_cell("abcdefghij", max_width=7), "abcd...")

        table = render_table(
            ["ID", "Title", "Priority"],
            [[1, "Short", "high"], [2, "Longer title", "low"]],
            use_color=False,
        )
        lines = table.splitlines()
        self.assertEqual(len(lines), 4)
        self.assertIn("ID | Title        | Priority", lines[0])
        self.assertIn("---+--------------+---------", lines[1])
        self.assertIn("1  | Short        | high", lines[2])


if __name__ == "__main__":
    unittest.main()
