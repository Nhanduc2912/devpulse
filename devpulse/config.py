"""Configuration management for DevPulse."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Config:
    """Runtime configuration for DevPulse storage and behavior."""

    data_dir: Path
    db_path: Path

    @classmethod
    def from_env(cls, data_dir: Path | None = None) -> Config:
        """Build configuration using DEVPULSE_DATA_DIR or default home directory."""
        if data_dir is not None:
            base = Path(data_dir)
        elif env_dir := os.environ.get("DEVPULSE_DATA_DIR"):
            base = Path(env_dir)
        else:
            base = Path.home() / ".devpulse"
        return cls(data_dir=base, db_path=base / "devpulse.db")
