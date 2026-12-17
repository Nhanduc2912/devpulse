"""Unit tests for DevPulse configuration loading."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from devpulse.config import Config


class ConfigTests(unittest.TestCase):
    def setUp(self) -> None:
        self.prev_env = os.environ.get("DEVPULSE_DATA_DIR")

    def tearDown(self) -> None:
        if self.prev_env is None:
            os.environ.pop("DEVPULSE_DATA_DIR", None)
        else:
            os.environ["DEVPULSE_DATA_DIR"] = self.prev_env

    def test_from_env_explicit_data_dir_overrides_env(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            os.environ["DEVPULSE_DATA_DIR"] = str(Path(tmp) / "env-dir")
            explicit = Path(tmp) / "explicit-dir"
            cfg = Config.from_env(data_dir=explicit)
            self.assertEqual(cfg.data_dir, explicit)
            self.assertEqual(cfg.db_path, explicit / "devpulse.db")

    def test_from_env_uses_environment_variable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env_path = Path(tmp) / "custom-pulse"
            os.environ["DEVPULSE_DATA_DIR"] = str(env_path)
            cfg = Config.from_env()
            self.assertEqual(cfg.data_dir, env_path)
            self.assertEqual(cfg.db_path, env_path / "devpulse.db")

    def test_from_env_defaults_to_home(self) -> None:
        os.environ.pop("DEVPULSE_DATA_DIR", None)
        cfg = Config.from_env()
        expected = Path.home() / ".devpulse"
        self.assertEqual(cfg.data_dir, expected)
        self.assertEqual(cfg.db_path, expected / "devpulse.db")


if __name__ == "__main__":
    unittest.main()
