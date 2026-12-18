"""Terminal color and aligned table formatting utilities for DevPulse."""

from __future__ import annotations

import os
import sys
from typing import Iterable, Sequence, TextIO

ANSI_CODES = {
    "reset": "\033[0m",
    "bold": "\033[1m",
    "dim": "\033[2m",
    "red": "\033[31m",
    "green": "\033[32m",
    "yellow": "\033[33m",
    "blue": "\033[34m",
    "cyan": "\033[36m",
}


def supports_color(stream: TextIO | None = None) -> bool:
    """Return True if ANSI colors should be emitted for the given stream."""
    if os.environ.get("NO_COLOR") is not None:
        return False
    target = stream if stream is not None else sys.stdout
    isatty = getattr(target, "isatty", None)
    return bool(isatty and isatty())


def colorize(text: str, color: str, *, enabled: bool | None = None) -> str:
    """Wrap text with an ANSI color code when color output is enabled."""
    use_color = supports_color() if enabled is None else enabled
    if not use_color:
        return text
    code = ANSI_CODES.get(color)
    if not code:
        return text
    return f"{code}{text}{ANSI_CODES['reset']}"


def truncate_cell(value: object, max_width: int = 48) -> str:
    """Normalize newlines and truncate a cell string cleanly."""
    text = str(value).replace("\r", " ").replace("\n", " ")
    if max_width < 4 or len(text) <= max_width:
        return text
    return text[: max_width - 3] + "..."


def render_table(
    headers: Sequence[str],
    rows: Iterable[Sequence[object]],
    *,
    max_col_width: int = 48,
    use_color: bool = False,
) -> str:
    """Render an aligned plain-text table with optional colored header."""
    str_headers = [truncate_cell(h, max_col_width) for h in headers]
    str_rows = [
        [truncate_cell(cell, max_col_width) for cell in row] for row in rows
    ]

    widths = [len(h) for h in str_headers]
    for row in str_rows:
        for idx, cell in enumerate(row):
            if idx < len(widths) and len(cell) > widths[idx]:
                widths[idx] = len(cell)

    def _format_row(cells: Sequence[str]) -> str:
        padded = [cells[i].ljust(widths[i]) for i in range(len(widths))]
        return " | ".join(padded)

    header_line = _format_row(str_headers)
    if use_color:
        header_line = colorize(header_line, "bold", enabled=True)
    separator = "-+-".join("-" * w for w in widths)
    lines = [header_line, separator]
    lines.extend(_format_row(row) for row in str_rows)
    return "\n".join(lines)
