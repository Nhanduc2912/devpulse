"""Built-in local HTTP server and REST JSON API for DevPulse."""

from __future__ import annotations

import json
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

from devpulse import __version__
from devpulse.analytics import (
    build_dashboard_summary,
    compute_daily_stats,
    compute_trend_stats,
    compute_weekly_stats,
)
from devpulse.storage import Storage

MAX_REQUEST_BYTES = 1_048_576


class DevPulseHTTPServer(ThreadingHTTPServer):
    """Threaded HTTP server carrying shared DevPulse storage state."""

    daemon_threads = True

    def __init__(
        self,
        server_address: tuple[str, int],
        storage: Storage,
        *,
        quiet: bool = False,
    ) -> None:
        self.storage = storage
        self.quiet = quiet
        super().__init__(server_address, DevPulseRequestHandler)


class DevPulseRequestHandler(BaseHTTPRequestHandler):
    """HTTP handler serving the DevPulse REST JSON API and dashboard."""

    server: DevPulseHTTPServer

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        if not getattr(self.server, "quiet", False):
            super().log_message(format, *args)

    @property
    def storage(self) -> Storage:
        return self.server.storage

    def _send_bytes(
        self,
        status: int,
        body: bytes,
        content_type: str,
        *,
        cache_control: str = "no-store",
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", cache_control)
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, status: int, payload: Any) -> None:
        encoded = json.dumps(payload, indent=2).encode("utf-8")
        self._send_bytes(status, encoded, "application/json; charset=utf-8")

    def _send_error_json(self, status: int, message: str) -> None:
        self._send_json(status, {"error": message})

    def _read_json_body(self) -> dict[str, Any]:
        raw_length = self.headers.get("Content-Length", "0").strip()
        try:
            length = int(raw_length)
        except ValueError as exc:
            raise ValueError("Invalid Content-Length header.") from exc
        if length < 0 or length > MAX_REQUEST_BYTES:
            raise ValueError("Request body exceeds maximum allowed size.")
        if length == 0:
            return {}
        raw_body = self.rfile.read(length)
        try:
            parsed = json.loads(raw_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("Request body must be valid JSON.") from exc
        if not isinstance(parsed, dict):
            raise ValueError("JSON request body must be an object.")
        return parsed

    @staticmethod
    def _first_param(query: dict[str, list[str]], key: str) -> str | None:
        values = query.get(key)
        if not values:
            return None
        value = values[0].strip()
        return value or None

    @staticmethod
    def _parse_int_param(
        query: dict[str, list[str]], key: str, default: int
    ) -> int:
        raw = DevPulseRequestHandler._first_param(query, key)
        if raw is None:
            return default
        try:
            return int(raw)
        except ValueError as exc:
            raise ValueError(f"Query parameter '{key}' must be an integer.") from exc

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)

        try:
            if path == "/api/health":
                self._send_json(
                    HTTPStatus.OK,
                    {"status": "ok", "version": __version__},
                )
                return

            if path == "/api/summary":
                target_date = self._first_param(query, "date")
                self._send_json(
                    HTTPStatus.OK,
                    build_dashboard_summary(self.storage, target_date=target_date),
                )
                return

            if path == "/api/stats/daily":
                target_date = self._first_param(query, "date")
                stats = compute_daily_stats(self.storage, target_date=target_date)
                self._send_json(HTTPStatus.OK, stats.to_dict())
                return

            if path == "/api/stats/weekly":
                end_date = self._first_param(query, "end_date") or self._first_param(
                    query, "date"
                )
                stats = compute_weekly_stats(self.storage, end_date=end_date)
                self._send_json(HTTPStatus.OK, stats.to_dict())
                return

            if path == "/api/stats/trends":
                days = self._parse_int_param(query, "days", 14)
                end_date = self._first_param(query, "end_date") or self._first_param(
                    query, "date"
                )
                trends = compute_trend_stats(self.storage, days=days, end_date=end_date)
                self._send_json(HTTPStatus.OK, trends.to_dict())
                return

            self._send_error_json(HTTPStatus.NOT_FOUND, f"Unknown endpoint: {path}")
        except ValueError as exc:
            self._send_error_json(HTTPStatus.BAD_REQUEST, str(exc))

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        self._send_error_json(HTTPStatus.NOT_FOUND, f"Unknown endpoint: {parsed.path}")

    def do_DELETE(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        self._send_error_json(HTTPStatus.NOT_FOUND, f"Unknown endpoint: {parsed.path}")


def create_server(
    storage: Storage,
    host: str = "127.0.0.1",
    port: int = 8420,
    *,
    quiet: bool = False,
) -> DevPulseHTTPServer:
    """Create a configured DevPulse HTTP server instance."""
    return DevPulseHTTPServer((host, port), storage, quiet=quiet)
