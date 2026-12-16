"""Unit tests for DevPulse CLI commands."""

from __future__ import annotations

import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from devpulse.cli import main


class CliTaskTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.prev_env = os.environ.get("DEVPULSE_DATA_DIR")
        os.environ["DEVPULSE_DATA_DIR"] = str(Path(self.tmp_dir.name))

    def tearDown(self) -> None:
        if self.prev_env is None:
            os.environ.pop("DEVPULSE_DATA_DIR", None)
        else:
            os.environ["DEVPULSE_DATA_DIR"] = self.prev_env
        self.tmp_dir.cleanup()

    def _run_cli(self, *args: str) -> tuple[int, str]:
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = main(list(args))
        return code, buf.getvalue()

    def test_task_lifecycle(self) -> None:
        code, out = self._run_cli("task", "add", "Build CLI", "--priority", "high")
        self.assertEqual(code, 0)
        self.assertIn("Added (high): Build CLI", out)

        code, out = self._run_cli("task", "list")
        self.assertEqual(code, 0)
        self.assertIn("#1 (high) Build CLI", out)

        code, out = self._run_cli("task", "done", "1")
        self.assertEqual(code, 0)
        self.assertIn("Completed task #1", out)

        code, out = self._run_cli("task", "rm", "1")
        self.assertEqual(code, 0)
        self.assertIn("Deleted task #1", out)


if __name__ == "__main__":
    unittest.main()
