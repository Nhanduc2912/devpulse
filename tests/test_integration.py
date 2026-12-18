"""End-to-end integration tests for DevPulse CLI and persistence."""

from __future__ import annotations

import csv
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from devpulse.cli import main


class DevPulseIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.prev_env = os.environ.get("DEVPULSE_DATA_DIR")
        os.environ["DEVPULSE_DATA_DIR"] = self.tmp_dir.name

    def tearDown(self) -> None:
        if self.prev_env is None:
            os.environ.pop("DEVPULSE_DATA_DIR", None)
        else:
            os.environ["DEVPULSE_DATA_DIR"] = self.prev_env
        self.tmp_dir.cleanup()

    def _run(self, *args: str) -> tuple[int, str]:
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = main(list(args))
        return code, buf.getvalue()

    def test_end_to_end_productivity_workflow(self) -> None:
        # 1. Create tasks and complete one
        self.assertEqual(
            self._run("task", "add", "Implement API", "--priority", "high", "--tags", "api")[0],
            0,
        )
        self.assertEqual(self._run("task", "add", "Write guide", "--due", "2026-12-25")[0], 0)
        self.assertEqual(self._run("task", "done", "1")[0], 0)

        # 2. Run a linked focus session and log another
        self.assertEqual(
            self._run("timer", "start", "API coding", "--minutes", "25", "--task-id", "1")[0],
            0,
        )
        self.assertEqual(self._run("timer", "stop", "--minutes", "30")[0], 0)
        self.assertEqual(self._run("timer", "log", "Review PR", "--minutes", "15")[0], 0)

        # 3. Record note and snippet
        self.assertEqual(
            self._run("note", "add", "Retro", "--body", "Smooth sprint", "--tags", "team")[0],
            0,
        )
        self.assertEqual(
            self._run(
                "snippet",
                "add",
                "Read file",
                "--lang",
                "python",
                "--code",
                "Path('a').read_text()",
            )[0],
            0,
        )

        # 4. Track a multi-day habit streak
        self.assertEqual(self._run("habit", "add", "Deep work", "--target", "5")[0], 0)
        self.assertEqual(self._run("habit", "check", "1", "--date", "2026-12-17")[0], 0)
        self.assertEqual(self._run("habit", "check", "1", "--date", "2026-12-18")[0], 0)
        code, streak_out = self._run("habit", "streak", "--as-of", "2026-12-18", "--table")
        self.assertEqual(code, 0)
        self.assertIn("2d", streak_out)

        # 5. Export full JSON & CSV backups
        json_backup = Path(self.tmp_dir.name) / "devpulse.json"
        self.assertEqual(
            self._run("export", "--format", "json", "--output", str(json_backup))[0],
            0,
        )
        snapshot = json.loads(json_backup.read_text(encoding="utf-8"))
        self.assertEqual(len(snapshot["tasks"]), 2)
        self.assertEqual(len(snapshot["sessions"]), 2)
        self.assertEqual(len(snapshot["notes"]), 1)
        self.assertEqual(len(snapshot["snippets"]), 1)
        self.assertEqual(len(snapshot["habits"]), 1)
        self.assertEqual(len(snapshot["habit_logs"]), 2)

        code, csv_out = self._run("export", "--format", "csv")
        self.assertEqual(code, 0)
        rows = list(csv.reader(io.StringIO(csv_out)))
        self.assertGreaterEqual(len(rows), 7)

        # 6. Export weekly stats JSON
        code, stats_json = self._run("stats", "export", "--period", "weekly", "--format", "json")
        self.assertEqual(code, 0)
        parsed_stats = json.loads(stats_json)
        self.assertEqual(parsed_stats["tasks_completed"], 1)
        self.assertEqual(parsed_stats["focus_minutes"], 45)
        self.assertEqual(parsed_stats["active_habits"], 1)

        # 7. Generate shell completions
        for shell in ("bash", "zsh", "powershell"):
            code, script = self._run("completion", shell)
            self.assertEqual(code, 0)
            self.assertIn("devpulse", script)


if __name__ == "__main__":
    unittest.main()
