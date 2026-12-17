"""Command-line interface for DevPulse."""

from __future__ import annotations

import argparse
from typing import Sequence

from devpulse import __version__
from devpulse.config import Config
from devpulse.storage import Storage


def build_parser() -> argparse.ArgumentParser:
    """Create the root CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="devpulse",
        description="DevPulse: modular developer productivity CLI.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    task_parser = subparsers.add_parser("task", help="Manage developer tasks.")
    task_sub = task_parser.add_subparsers(dest="task_action", required=True)

    add_cmd = task_sub.add_parser("add", help="Add a new task.")
    add_cmd.add_argument("title", help="Task title.")
    add_cmd.add_argument(
        "--priority",
        choices=["low", "medium", "high"],
        default="medium",
        help="Task priority level.",
    )
    add_cmd.add_argument(
        "--tags",
        default="",
        help="Comma-separated task tags.",
    )
    add_cmd.add_argument(
        "--due",
        default=None,
        help="Optional due date in YYYY-MM-DD format.",
    )

    list_cmd = task_sub.add_parser("list", help="List tasks.")
    list_cmd.add_argument(
        "--status",
        choices=["todo", "done"],
        default=None,
        help="Filter tasks by status.",
    )
    list_cmd.add_argument(
        "--tag",
        default=None,
        help="Filter tasks by tag.",
    )
    list_cmd.add_argument(
        "--search",
        default=None,
        help="Search tasks by title or tag.",
    )
    list_cmd.add_argument(
        "--sort",
        choices=["newest", "priority", "due"],
        default="newest",
        help="Sort order for task listing.",
    )

    done_cmd = task_sub.add_parser("done", help="Mark a task as completed.")
    done_cmd.add_argument("task_id", type=int, help="Numeric task ID.")

    rm_cmd = task_sub.add_parser("rm", help="Delete a task.")
    rm_cmd.add_argument("task_id", type=int, help="Numeric task ID.")

    return parser


def _format_task_meta(tags: tuple[str, ...], due_date: str | None) -> str:
    parts: list[str] = []
    if tags:
        parts.append(f"[{', '.join(tags)}]")
    if due_date:
        parts.append(f"(due: {due_date})")
    return (" " + " ".join(parts)) if parts else ""


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point."""
    parser = build_parser()
    args = parser.parse_args(argv)
    config = Config.from_env()
    storage = Storage(config.db_path)

    if args.command == "task":
        if args.task_action == "add":
            try:
                task = storage.add_task(
                    args.title,
                    priority=args.priority,
                    tags=args.tags,
                    due_date=args.due,
                )
            except ValueError as exc:
                print(f"Error: {exc}")
                return 1
            meta = _format_task_meta(task.tags, task.due_date)
            print(f"[{task.id}] Added ({task.priority}): {task.title}{meta}")
            return 0
        if args.task_action == "list":
            tasks = storage.list_tasks(
                status=args.status,
                tag=args.tag,
                search=args.search,
                sort_by=args.sort,
            )
            if not tasks:
                print("No tasks found.")
                return 0
            for task in tasks:
                mark = "x" if task.status == "done" else " "
                meta = _format_task_meta(task.tags, task.due_date)
                print(f"[{mark}] #{task.id} ({task.priority}) {task.title}{meta}")
            return 0
        if args.task_action == "done":
            if storage.complete_task(args.task_id):
                print(f"Completed task #{args.task_id}.")
                return 0
            print(f"Task #{args.task_id} not found or already completed.")
            return 1
        if args.task_action == "rm":
            if storage.delete_task(args.task_id):
                print(f"Deleted task #{args.task_id}.")
                return 0
            print(f"Task #{args.task_id} not found.")
            return 1

    return 1
