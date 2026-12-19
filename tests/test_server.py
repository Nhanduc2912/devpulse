"""Unit tests for the DevPulse local HTTP server and REST API."""

from __future__ import annotations

import json
import tempfile
import threading
import unittest
from pathlib import Path
from typing import Any
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from devpulse import __version__
from devpulse.server import create_server
from devpulse.storage import Storage


class ServerApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp_dir.name) / "server.db"
        self.storage = Storage(self.db_path)
        self.server = create_server(self.storage, host="127.0.0.1", port=0, quiet=True)
        self.port = self.server.server_port
        self.base_url = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.tmp_dir.cleanup()

    def _request_json(
        self,
        path: str,
        *,
        method: str = "GET",
        body: dict[str, Any] | None = None,
    ) -> tuple[int, Any]:
        data = None
        headers: dict[str, str] = {}
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = Request(f"{self.base_url}{path}", data=data, headers=headers, method=method)
        try:
            with urlopen(req, timeout=5) as resp:
                raw = resp.read().decode("utf-8")
                return resp.status, json.loads(raw)
        except HTTPError as err:
            raw = err.read().decode("utf-8")
            return err.code, json.loads(raw)

    def test_health_and_unknown_endpoint(self) -> None:
        status, payload = self._request_json("/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["version"], __version__)

        status, err_payload = self._request_json("/api/does-not-exist")
        self.assertEqual(status, 404)
        self.assertIn("error", err_payload)

    def test_summary_and_stats_endpoints(self) -> None:
        t = self.storage.add_task("API design", priority="high")
        self.storage.complete_task(t.id)
        self.storage.log_session("Server work", duration_minutes=30, task_id=t.id)
        self.storage.add_habit("Code daily")

        status, summary = self._request_json("/api/summary")
        self.assertEqual(status, 200)
        self.assertEqual(summary["counts"]["tasks_done"], 1)
        self.assertEqual(summary["counts"]["habits"], 1)

        status, daily = self._request_json("/api/stats/daily")
        self.assertEqual(status, 200)
        self.assertEqual(daily["focus_minutes"], 30)

        status, weekly = self._request_json("/api/stats/weekly")
        self.assertEqual(status, 200)
        self.assertEqual(len(weekly["days"]), 7)

        status, trends = self._request_json("/api/stats/trends?days=10")
        self.assertEqual(status, 200)
        self.assertEqual(trends["window_days"], 10)
        self.assertEqual(len(trends["days"]), 10)

        status, bad = self._request_json("/api/stats/trends?days=abc")
        self.assertEqual(status, 400)
        self.assertIn("error", bad)


if __name__ == "__main__":
    unittest.main()
