"""Built-in local HTTP server and REST JSON API for DevPulse."""

from __future__ import annotations

import json
from dataclasses import asdict
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from devpulse import __version__
from devpulse.analytics import (
    build_dashboard_summary,
    build_standup_report,
    compute_activity_heatmap,
    compute_backlog_health,
    compute_daily_stats,
    compute_focus_by_tag,
    compute_focus_by_task,
    compute_focus_distribution,
    compute_focus_overview,
    compute_habit_progress,
    compute_period_comparison,
    compute_priority_breakdown,
    compute_tag_breakdown,
    compute_trend_stats,
    compute_vault_stats,
    compute_velocity_stats,
    compute_weekday_breakdown,
    compute_weekly_stats,
)
from devpulse.export import export_snapshot, export_standup_report, import_snapshot
from devpulse.storage import HabitStreak, Storage

EXPORT_CONTENT_TYPES: dict[str, str] = {
    "json": "application/json; charset=utf-8",
    "csv": "text/csv; charset=utf-8",
    "md": "text/markdown; charset=utf-8",
}

MAX_REQUEST_BYTES = 1_048_576
STATIC_DIR = Path(__file__).resolve().parent / "static"
STATIC_FILES: dict[str, tuple[str, str]] = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/static/styles.css": ("styles.css", "text/css; charset=utf-8"),
    "/static/app.js": ("app.js", "application/javascript; charset=utf-8"),
}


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
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", cache_control)
        if extra_headers:
            for key, val in extra_headers.items():
                self.send_header(key, val)
        self.end_headers()
        self.wfile.write(body)

    def _handle_task_transition(self, task_id: int, action: str) -> None:
        transition = (
            self.storage.complete_task
            if action == "done"
            else self.storage.reopen_task
        )
        transition(task_id)
        task = self.storage.get_task(task_id)
        if task is None:
            self._send_error_json(HTTPStatus.NOT_FOUND, f"Task #{task_id} not found.")
            return
        self._send_json(HTTPStatus.OK, {"task": asdict(task)})

    def _send_json(self, status: int, payload: Any) -> None:
        encoded = json.dumps(payload, indent=2).encode("utf-8")
        self._send_bytes(status, encoded, "application/json; charset=utf-8")

    def _drain_request_body(self) -> None:
        if getattr(self, "_body_drained", False):
            return
        self._body_drained = True
        raw_length = self.headers.get("Content-Length", "0").strip()
        try:
            length = int(raw_length)
        except ValueError:
            return
        if 0 < length <= MAX_REQUEST_BYTES:
            self.rfile.read(length)

    def _send_error_json(self, status: int, message: str) -> None:
        self._drain_request_body()
        self._send_json(status, {"error": message})

    def _read_json_body(self) -> dict[str, Any]:
        raw_length = self.headers.get("Content-Length", "0").strip()
        try:
            length = int(raw_length)
        except ValueError as exc:
            raise ValueError("Invalid Content-Length header.") from exc
        if length < 0 or length > MAX_REQUEST_BYTES:
            self._body_drained = True
            raise ValueError("Request body exceeds maximum allowed size.")
        if length == 0:
            self._body_drained = True
            return {}
        raw_body = self.rfile.read(length)
        self._body_drained = True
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

    @staticmethod
    def _optional_int_param(
        query: dict[str, list[str]], key: str
    ) -> int | None:
        if DevPulseRequestHandler._first_param(query, key) is None:
            return None
        return DevPulseRequestHandler._parse_int_param(query, key, 0)

    @staticmethod
    def _parse_positive_int_param(
        query: dict[str, list[str]], key: str, default: int
    ) -> int:
        value = DevPulseRequestHandler._parse_int_param(query, key, default)
        if value <= 0:
            raise ValueError(f"Query parameter '{key}' must be positive.")
        return value

    @staticmethod
    def _extract_sort_param(
        query: dict[str, list[str]], default: str = "newest"
    ) -> str:
        return DevPulseRequestHandler._first_param(query, "sort") or default

    @staticmethod
    def _extract_habit_filters(query: dict[str, list[str]]) -> dict[str, Any]:
        return {
            "as_of": DevPulseRequestHandler._first_param(query, "as_of"),
            "pending_only": DevPulseRequestHandler._parse_bool_param(
                query, "pending", False
            ),
            "search": DevPulseRequestHandler._first_param(query, "search"),
            "sort_by": DevPulseRequestHandler._extract_sort_param(query, default="id"),
        }

    @staticmethod
    def _extract_task_filters(query: dict[str, list[str]]) -> dict[str, Any]:
        return {
            "status": DevPulseRequestHandler._first_param(query, "status"),
            "priority": DevPulseRequestHandler._first_param(query, "priority"),
            "sort_by": DevPulseRequestHandler._extract_sort_param(query),
            "overdue": DevPulseRequestHandler._parse_bool_param(query, "overdue", False),
            "as_of": DevPulseRequestHandler._first_param(query, "as_of"),
            "due_within": DevPulseRequestHandler._optional_int_param(query, "due_within"),
            "no_due": DevPulseRequestHandler._parse_bool_param(query, "no_due", False),
            "due_today": DevPulseRequestHandler._parse_bool_param(query, "due_today", False),
            "stale_days": DevPulseRequestHandler._optional_int_param(query, "stale_days"),
            "completed_since": DevPulseRequestHandler._first_param(query, "completed_since"),
            "completed_until": DevPulseRequestHandler._first_param(query, "completed_until"),
            **DevPulseRequestHandler._extract_tagged_filters(query),
        }

    @staticmethod
    def _extract_timer_filters(query: dict[str, list[str]]) -> dict[str, Any]:
        return {
            "limit": DevPulseRequestHandler._parse_positive_int_param(query, "limit", 20),
            "status": DevPulseRequestHandler._first_param(query, "status"),
            "task_id": DevPulseRequestHandler._optional_int_param(query, "task_id"),
            "unlinked": DevPulseRequestHandler._parse_bool_param(query, "unlinked", False),
            "search": DevPulseRequestHandler._first_param(query, "search"),
            "sort_by": DevPulseRequestHandler._extract_sort_param(query),
            "min_minutes": DevPulseRequestHandler._optional_int_param(query, "min_minutes"),
            "max_minutes": DevPulseRequestHandler._optional_int_param(query, "max_minutes"),
            **DevPulseRequestHandler._extract_date_range(query),
        }

    @staticmethod
    def _parse_bool_param(
        query: dict[str, list[str]], key: str, default: bool = False
    ) -> bool:
        raw = DevPulseRequestHandler._first_param(query, key)
        if raw is None:
            return default
        lowered = raw.lower()
        if lowered in {"true", "1", "yes"}:
            return True
        if lowered in {"false", "0", "no"}:
            return False
        raise ValueError(f"Query parameter '{key}' must be a boolean.")

    @staticmethod
    def _extract_date_range(query: dict[str, list[str]]) -> dict[str, str | None]:
        return {
            "since": DevPulseRequestHandler._first_param(query, "since"),
            "until": DevPulseRequestHandler._first_param(query, "until"),
        }

    @staticmethod
    def _extract_tagged_filters(query: dict[str, list[str]]) -> dict[str, Any]:
        return {
            "tag": DevPulseRequestHandler._first_param(query, "tag"),
            "untagged": DevPulseRequestHandler._parse_bool_param(query, "untagged", False),
            "search": DevPulseRequestHandler._first_param(query, "search"),
            **DevPulseRequestHandler._extract_date_range(query),
        }

    @staticmethod
    def _extract_vault_filters(query: dict[str, list[str]]) -> dict[str, Any]:
        return {
            "sort_by": DevPulseRequestHandler._extract_sort_param(query),
            **DevPulseRequestHandler._extract_tagged_filters(query),
        }

    @staticmethod
    def _require_str(data: dict[str, Any], key: str) -> str:
        val = data.get(key)
        if not isinstance(val, str):
            raise ValueError(f"Field '{key}' must be a string.")
        return val

    @staticmethod
    def _optional_int(data: dict[str, Any], key: str) -> int | None:
        val = data.get(key)
        if val is None:
            return None
        if isinstance(val, bool) or not isinstance(val, int):
            raise ValueError(f"Field '{key}' must be an integer.")
        return val

    @staticmethod
    def _optional_str(data: dict[str, Any], key: str) -> str | None:
        val = data.get(key)
        if val is None:
            return None
        if not isinstance(val, str):
            raise ValueError(f"Field '{key}' must be a string.")
        return val

    @staticmethod
    def _validate_tags(val: Any) -> Any:
        if val is None or isinstance(val, str):
            return val
        if isinstance(val, list) and all(isinstance(item, str) for item in val):
            return val
        raise ValueError("Field 'tags' must be a string or list of strings.")

    @staticmethod
    def _extract_patch_updates(
        data: dict[str, Any],
        str_fields: tuple[str, ...],
        *,
        int_fields: tuple[str, ...] = (),
        nullable_int_fields: tuple[str, ...] = (),
        allow_tags: bool = True,
        allow_nullable_due: bool = False,
    ) -> dict[str, Any]:
        updates: dict[str, Any] = {}
        for field in str_fields:
            if field in data:
                updates[field] = DevPulseRequestHandler._require_str(data, field)
        for field in int_fields:
            if field in data:
                val = data[field]
                if isinstance(val, bool) or not isinstance(val, int):
                    raise ValueError(f"Field '{field}' must be an integer.")
                updates[field] = val
        for field in nullable_int_fields:
            if field in data:
                val = data[field]
                if val is not None and (isinstance(val, bool) or not isinstance(val, int)):
                    raise ValueError(f"Field '{field}' must be an integer or null.")
                updates[field] = val
        if allow_tags and "tags" in data:
            updates["tags"] = DevPulseRequestHandler._validate_tags(data["tags"])
        if allow_nullable_due and "due_date" in data:
            due_val = data["due_date"]
            if due_val is not None and not isinstance(due_val, str):
                raise ValueError("Field 'due_date' must be a string or null.")
            updates["due_date"] = due_val
        if not updates:
            raise ValueError("No updatable fields provided.")
        return updates

    @staticmethod
    def _parse_resource_path(
        path: str, resource: str
    ) -> tuple[int, str | None] | None:
        """Match '/api/<resource>/<id>' or '/api/<resource>/<id>/<action>'."""
        prefix = f"/api/{resource}/"
        if not path.startswith(prefix):
            return None
        rest = path[len(prefix) :].strip("/")
        if not rest:
            return None
        parts = rest.split("/")
        if len(parts) > 2:
            return None
        try:
            item_id = int(parts[0])
        except ValueError:
            return None
        if item_id <= 0:
            return None
        action = parts[1] if len(parts) == 2 else None
        return item_id, action

    @staticmethod
    def _serialize_habit_streak(item: HabitStreak) -> dict[str, Any]:
        return {
            "id": item.habit.id,
            "name": item.habit.name,
            "target_per_week": item.habit.target_per_week,
            "created_at": item.habit.created_at,
            "current_streak": item.current_streak,
            "longest_streak": item.longest_streak,
            "total_checkins": item.total_checkins,
            "weekly_checkins": item.weekly_checkins,
            "checked_today": item.checked_today,
            "last_checked_date": item.last_checked_date,
        }

    def _handle_stats_get(
        self, path: str, query: dict[str, list[str]]
    ) -> bool:
        if path == "/api/stats/daily":
            target_date = self._first_param(query, "date")
            self._send_json(
                HTTPStatus.OK,
                compute_daily_stats(self.storage, target_date=target_date).to_dict(),
            )
            return True

        end_or_date = self._first_param(query, "end_date") or self._first_param(
            query, "date"
        )
        as_of_or_date = self._first_param(query, "as_of") or self._first_param(
            query, "date"
        )

        if path == "/api/stats/weekly":
            self._send_json(
                HTTPStatus.OK,
                compute_weekly_stats(self.storage, end_date=end_or_date).to_dict(),
            )
            return True

        dated_window_routes = {
            "/api/stats/trends": (compute_trend_stats, "days", 14),
            "/api/stats/compare": (compute_period_comparison, "days", 7),
            "/api/stats/velocity": (compute_velocity_stats, "weeks", 6),
            "/api/stats/vault": (compute_vault_stats, "days", 30),
        }
        if path in dated_window_routes:
            fn, param_key, default_count = dated_window_routes[path]
            count = self._parse_int_param(query, param_key, default_count)
            self._send_json(
                HTTPStatus.OK,
                fn(self.storage, **{param_key: count, "end_date": end_or_date}).to_dict(),
            )
            return True

        if path == "/api/stats/focus-overview":
            days = self._optional_int_param(query, "days")
            overview = compute_focus_overview(
                self.storage, days=days, end_date=end_or_date
            )
            self._send_json(HTTPStatus.OK, overview.to_dict())
            return True

        windowed_routes = {
            "/api/stats/activity": compute_activity_heatmap,
            "/api/stats/weekdays": compute_weekday_breakdown,
        }
        if path in windowed_routes:
            days = self._parse_int_param(query, "days", 30)
            items = windowed_routes[path](
                self.storage, days=days, end_date=end_or_date
            )
            self._send_json(
                HTTPStatus.OK,
                {"window_days": days, "items": [item.to_dict() for item in items]},
            )
            return True

        focus_routes = {
            "/api/stats/focus-by-task": compute_focus_by_task,
            "/api/stats/focus-by-tag": compute_focus_by_tag,
            "/api/stats/focus-distribution": compute_focus_distribution,
            "/api/stats/tags": compute_tag_breakdown,
        }
        if path in focus_routes:
            days = self._optional_int_param(query, "days")
            items = focus_routes[path](self.storage, days=days, end_date=end_or_date)
            self._send_json(
                HTTPStatus.OK, {"items": [item.to_dict() for item in items]}
            )
            return True

        as_of_routes = {
            "/api/stats/priorities": compute_priority_breakdown,
            "/api/stats/habits": compute_habit_progress,
        }
        if path in as_of_routes:
            items = as_of_routes[path](self.storage, as_of=as_of_or_date)
            self._send_json(
                HTTPStatus.OK, {"items": [item.to_dict() for item in items]}
            )
            return True

        if path == "/api/stats/backlog":
            stale_days = self._parse_int_param(query, "stale_days", 14)
            self._send_json(
                HTTPStatus.OK,
                compute_backlog_health(
                    self.storage, stale_days=stale_days, as_of=as_of_or_date
                ).to_dict(),
            )
            return True

        return False

    def _handle_single_resource_get(
        self, path: str, query: dict[str, list[str]]
    ) -> bool:
        habit_match = self._parse_resource_path(path, "habits")
        if habit_match is not None and habit_match[1] in {None, "logs"}:
            habit_id, action = habit_match
            if self.storage.get_habit(habit_id) is None:
                self._send_error_json(
                    HTTPStatus.NOT_FOUND, f"Habit #{habit_id} not found."
                )
                return True
            if action == "logs":
                limit = self._parse_positive_int_param(query, "limit", 30)
                logs = self.storage.list_habit_logs(
                    habit_id=habit_id,
                    limit=limit,
                    **self._extract_date_range(query),
                )
                self._send_json(
                    HTTPStatus.OK,
                    {"habit_id": habit_id, "logs": [asdict(log) for log in logs]},
                )
                return True
            as_of = self._first_param(query, "as_of")
            streak = self.storage.get_habit_streak(habit_id, as_of=as_of)
            self._send_json(
                HTTPStatus.OK, {"habit": self._serialize_habit_streak(streak)}
            )
            return True

        single_routes = (
            ("tasks", "task", "Task", self.storage.get_task),
            ("timer", "session", "Focus session", self.storage.get_session),
            ("notes", "note", "Note", self.storage.get_note),
            ("snippets", "snippet", "Snippet", self.storage.get_snippet),
        )
        for resource, key, label, getter in single_routes:
            item_match = self._parse_resource_path(path, resource)
            if item_match is not None and item_match[1] is None:
                item_id = item_match[0]
                item = getter(item_id)
                if item is None:
                    self._send_error_json(
                        HTTPStatus.NOT_FOUND, f"{label} #{item_id} not found."
                    )
                    return True
                self._send_json(HTTPStatus.OK, {key: asdict(item)})
                return True

        return False

    def _handle_static_get(self, path: str) -> bool:
        if path not in STATIC_FILES:
            return False
        filename, content_type = STATIC_FILES[path]
        asset_path = STATIC_DIR / filename
        if not asset_path.is_file():
            self._send_error_json(
                HTTPStatus.NOT_FOUND, f"Dashboard asset missing: {filename}"
            )
            return True
        self._send_bytes(
            HTTPStatus.OK,
            asset_path.read_bytes(),
            content_type,
            cache_control="no-cache",
        )
        return True

    def _handle_search_or_export_get(
        self, path: str, query: dict[str, list[str]]
    ) -> bool:
        if path == "/api/search":
            q = self._first_param(query, "q") or ""
            entity = self._first_param(query, "entity") or "all"
            results = self.storage.search_workspace(q, entity=entity)
            self._send_json(
                HTTPStatus.OK,
                {
                    "query": q,
                    "entity": entity,
                    "tasks": [asdict(t) for t in results["tasks"]],
                    "notes": [asdict(n) for n in results["notes"]],
                    "snippets": [asdict(s) for s in results["snippets"]],
                    "habits": [asdict(h) for h in results["habits"]],
                },
            )
            return True

        if path == "/api/tags":
            entity = self._first_param(query, "entity") or "all"
            tag_counts = self.storage.count_tags(entity=entity)
            self._send_json(
                HTTPStatus.OK,
                {
                    "entity": entity,
                    "tags": [
                        {"tag": tag, "count": count} for tag, count in tag_counts
                    ],
                },
            )
            return True

        if path == "/api/export":
            fmt = self._first_param(query, "format") or "json"
            entity = self._first_param(query, "entity") or "all"
            exported = export_snapshot(self.storage, fmt=fmt, entity=entity)
            content_type = EXPORT_CONTENT_TYPES[fmt]
            self._send_bytes(
                HTTPStatus.OK,
                exported.encode("utf-8"),
                content_type,
                extra_headers={
                    "Content-Disposition": f'attachment; filename="devpulse-export.{fmt}"'
                },
            )
            return True

        return False

    def _handle_timer_create_post(self, action: str) -> None:
        data = self._read_json_body()
        label = self._require_str(data, "label")
        minutes = self._optional_int(data, "minutes")
        task_id = self._optional_int(data, "task_id")
        resolved_minutes = 25 if minutes is None else minutes
        if action == "start":
            session = self.storage.start_timer(
                label,
                duration_minutes=resolved_minutes,
                task_id=task_id,
            )
        else:
            session = self.storage.log_session(
                label,
                duration_minutes=resolved_minutes,
                task_id=task_id,
                on_date=self._optional_str(data, "date"),
            )
        self._send_json(HTTPStatus.CREATED, {"session": asdict(session)})

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)

        try:
            if self._handle_static_get(path):
                return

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

            if path == "/api/standup":
                target_date = self._first_param(query, "date")
                report = build_standup_report(self.storage, target_date=target_date)
                self._send_json(
                    HTTPStatus.OK,
                    {
                        **report.to_dict(),
                        "markdown": export_standup_report(report, fmt="md"),
                    },
                )
                return

            if self._handle_stats_get(path, query):
                return

            if self._handle_search_or_export_get(path, query):
                return

            if path == "/api/tasks":
                tasks = self.storage.list_tasks(**self._extract_task_filters(query))
                self._send_json(
                    HTTPStatus.OK,
                    {"tasks": [asdict(task) for task in tasks]},
                )
                return

            if path == "/api/timer":
                active = self.storage.get_active_session()
                sessions = self.storage.list_sessions(**self._extract_timer_filters(query))
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "active": asdict(active) if active is not None else None,
                        "sessions": [asdict(s) for s in sessions],
                    },
                )
                return

            if path == "/api/habits":
                streaks = self.storage.list_habit_streaks(
                    **self._extract_habit_filters(query)
                )
                self._send_json(
                    HTTPStatus.OK,
                    {"habits": [self._serialize_habit_streak(item) for item in streaks]},
                )
                return

            if path == "/api/notes":
                notes = self.storage.list_notes(**self._extract_vault_filters(query))
                self._send_json(
                    HTTPStatus.OK,
                    {"notes": [asdict(note) for note in notes]},
                )
                return

            if path == "/api/snippets":
                snippets = self.storage.list_snippets(
                    language=self._first_param(query, "lang")
                    or self._first_param(query, "language"),
                    **self._extract_vault_filters(query),
                )
                self._send_json(
                    HTTPStatus.OK,
                    {"snippets": [asdict(snippet) for snippet in snippets]},
                )
                return

            if path == "/api/snippets/languages":
                counts = self.storage.count_snippets_by_language()
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "languages": [
                            {"language": lang, "count": count} for lang, count in counts
                        ]
                    },
                )
                return

            if self._handle_single_resource_get(path, query):
                return

            self._send_error_json(HTTPStatus.NOT_FOUND, f"Unknown endpoint: {path}")
        except ValueError as exc:
            self._send_error_json(HTTPStatus.BAD_REQUEST, str(exc))

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path

        try:
            if path == "/api/tasks":
                data = self._read_json_body()
                title = self._require_str(data, "title")
                task = self.storage.add_task(
                    title,
                    priority=str(data.get("priority", "medium")),
                    tags=self._validate_tags(data.get("tags")),
                    due_date=data.get("due_date"),
                )
                self._send_json(HTTPStatus.CREATED, {"task": asdict(task)})
                return

            if path == "/api/tasks/clear-done":
                data = self._read_json_body()
                before = self._optional_str(data, "before")
                deleted = self.storage.clear_completed_tasks(before=before)
                self._send_json(HTTPStatus.OK, {"deleted": deleted})
                return

            if path == "/api/tags/rename":
                data = self._read_json_body()
                old_tag = self._require_str(data, "old_tag")
                new_tag = self._require_str(data, "new_tag")
                updated = self.storage.rename_tag(old_tag, new_tag)
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "old_tag": old_tag.strip().lower(),
                        "new_tag": new_tag.strip().lower(),
                        "updated": updated,
                    },
                )
                return

            if path == "/api/tags/remove":
                data = self._read_json_body()
                tag = self._require_str(data, "tag")
                updated = self.storage.remove_tag(tag)
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "tag": tag.strip().lower(),
                        "updated": updated,
                    },
                )
                return

            if path == "/api/import":
                data = self._read_json_body()
                entity = data.get("entity", "all")
                if not isinstance(entity, str):
                    raise ValueError("Field 'entity' must be a string.")
                dry_run = data.get("dry_run", False)
                if not isinstance(dry_run, bool):
                    raise ValueError("Field 'dry_run' must be a boolean.")
                snapshot = data["snapshot"] if "snapshot" in data else data
                counts = import_snapshot(
                    self.storage,
                    snapshot,
                    entity=entity,
                    dry_run=dry_run,
                )
                self._send_json(HTTPStatus.OK, {**counts, "dry_run": dry_run})
                return

            task_match = self._parse_resource_path(path, "tasks")
            if task_match is not None and task_match[1] in {"done", "reopen"}:
                self._handle_task_transition(task_match[0], task_match[1])
                return

            if path == "/api/timer/start":
                self._handle_timer_create_post("start")
                return

            if path == "/api/timer/stop":
                data = self._read_json_body()
                completed = bool(data.get("completed", False))
                minutes = self._optional_int(data, "minutes")
                session = self.storage.stop_timer(
                    completed=completed,
                    actual_minutes=minutes,
                )
                if session is None:
                    self._send_error_json(
                        HTTPStatus.NOT_FOUND, "No active focus session."
                    )
                    return
                self._send_json(HTTPStatus.OK, {"session": asdict(session)})
                return

            if path == "/api/timer/log":
                self._handle_timer_create_post("log")
                return

            if path == "/api/timer/clear-stopped":
                self._drain_request_body()
                deleted = self.storage.clear_stopped_sessions()
                self._send_json(HTTPStatus.OK, {"deleted": deleted})
                return

            if path == "/api/habits":
                data = self._read_json_body()
                name = self._require_str(data, "name")
                target = self._optional_int(data, "target_per_week")
                habit = self.storage.add_habit(
                    name,
                    target_per_week=7 if target is None else target,
                )
                self._send_json(HTTPStatus.CREATED, {"habit": asdict(habit)})
                return

            bulk_habit_routes = {
                "/api/habits/check-all": (self.storage.check_all_habits, "checked"),
                "/api/habits/uncheck-all": (self.storage.uncheck_all_habits, "removed"),
            }
            if path in bulk_habit_routes:
                action_fn, count_key = bulk_habit_routes[path]
                data = self._read_json_body()
                on_date = self._optional_str(data, "date")
                count, check_date = action_fn(on_date=on_date)
                self._send_json(
                    HTTPStatus.OK, {count_key: count, "date": check_date}
                )
                return

            habit_match = self._parse_resource_path(path, "habits")
            if habit_match is not None and habit_match[1] in {"check", "uncheck"}:
                habit_id, action = habit_match
                data = self._read_json_body()
                on_date = self._optional_str(data, "date")
                if self.storage.get_habit(habit_id) is None:
                    self._send_error_json(
                        HTTPStatus.NOT_FOUND, f"Habit #{habit_id} not found."
                    )
                    return
                if action == "check":
                    changed, log_date = self.storage.check_habit(habit_id, on_date=on_date)
                    flag_key = "recorded"
                else:
                    changed, log_date = self.storage.uncheck_habit(habit_id, on_date=on_date)
                    flag_key = "removed"
                streak = self.storage.get_habit_streak(habit_id, as_of=log_date)
                self._send_json(
                    HTTPStatus.OK,
                    {
                        flag_key: changed,
                        "date": log_date,
                        "current_streak": streak.current_streak,
                        "longest_streak": streak.longest_streak,
                        "total_checkins": streak.total_checkins,
                        "weekly_checkins": streak.weekly_checkins,
                        "checked_today": streak.checked_today,
                    },
                )
                return

            if path == "/api/notes":
                data = self._read_json_body()
                title = self._require_str(data, "title")
                body = data.get("body", "")
                if not isinstance(body, str):
                    raise ValueError("Field 'body' must be a string.")
                note = self.storage.add_note(
                    title,
                    body=body,
                    tags=self._validate_tags(data.get("tags")) or (),
                )
                self._send_json(HTTPStatus.CREATED, {"note": asdict(note)})
                return

            if path == "/api/snippets":
                data = self._read_json_body()
                title = self._require_str(data, "title")
                language = self._require_str(data, "language")
                code = self._require_str(data, "code")
                snippet = self.storage.add_snippet(
                    title,
                    language=language,
                    code=code,
                    tags=self._validate_tags(data.get("tags")) or (),
                )
                self._send_json(HTTPStatus.CREATED, {"snippet": asdict(snippet)})
                return

            self._send_error_json(HTTPStatus.NOT_FOUND, f"Unknown endpoint: {path}")
        except ValueError as exc:
            self._send_error_json(HTTPStatus.BAD_REQUEST, str(exc))

    def do_PATCH(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path

        patch_routes = (
            (
                "tasks",
                "task",
                "Task",
                self.storage.update_task,
                ("title", "priority"),
                (),
                (),
                True,
                True,
            ),
            (
                "timer",
                "session",
                "Focus session",
                self.storage.update_session,
                ("label",),
                ("duration_minutes",),
                ("task_id",),
                False,
                False,
            ),
            (
                "notes",
                "note",
                "Note",
                self.storage.update_note,
                ("title", "body"),
                (),
                (),
                True,
                False,
            ),
            (
                "snippets",
                "snippet",
                "Snippet",
                self.storage.update_snippet,
                ("title", "language", "code"),
                (),
                (),
                True,
                False,
            ),
            (
                "habits",
                "habit",
                "Habit",
                self.storage.update_habit,
                ("name",),
                ("target_per_week",),
                (),
                False,
                False,
            ),
        )
        try:
            for (
                resource,
                key,
                label,
                updater,
                str_fields,
                int_fields,
                nullable_int_fields,
                allow_tags,
                allow_due,
            ) in patch_routes:
                match = self._parse_resource_path(path, resource)
                if match is not None and match[1] is None:
                    item_id = match[0]
                    data = self._read_json_body()
                    if resource == "timer" and "minutes" in data and "duration_minutes" not in data:
                        data = {**data, "duration_minutes": data["minutes"]}
                    updates = self._extract_patch_updates(
                        data,
                        str_fields,
                        int_fields=int_fields,
                        nullable_int_fields=nullable_int_fields,
                        allow_tags=allow_tags,
                        allow_nullable_due=allow_due,
                    )
                    updated = updater(item_id, **updates)
                    if updated is None:
                        self._send_error_json(
                            HTTPStatus.NOT_FOUND, f"{label} #{item_id} not found."
                        )
                        return
                    self._send_json(HTTPStatus.OK, {key: asdict(updated)})
                    return

            self._send_error_json(HTTPStatus.NOT_FOUND, f"Unknown endpoint: {path}")
        except ValueError as exc:
            self._send_error_json(HTTPStatus.BAD_REQUEST, str(exc))

    def do_DELETE(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path

        delete_routes = (
            ("tasks", self.storage.delete_task, "Task"),
            ("timer", self.storage.delete_session, "Focus session"),
            ("habits", self.storage.delete_habit, "Habit"),
            ("notes", self.storage.delete_note, "Note"),
            ("snippets", self.storage.delete_snippet, "Snippet"),
        )
        for resource, deleter, label in delete_routes:
            match = self._parse_resource_path(path, resource)
            if match is not None and match[1] is None:
                item_id = match[0]
                if deleter(item_id):
                    self._send_json(HTTPStatus.OK, {"deleted": True, "id": item_id})
                    return
                self._send_error_json(
                    HTTPStatus.NOT_FOUND, f"{label} #{item_id} not found."
                )
                return

        self._send_error_json(HTTPStatus.NOT_FOUND, f"Unknown endpoint: {path}")


def create_server(
    storage: Storage,
    host: str = "127.0.0.1",
    port: int = 8420,
    *,
    quiet: bool = False,
) -> DevPulseHTTPServer:
    """Create a configured DevPulse HTTP server instance."""
    return DevPulseHTTPServer((host, port), storage, quiet=quiet)
