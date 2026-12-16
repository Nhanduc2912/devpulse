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

    list_cmd = task_sub.add_parser("list", help="List tasks.")
    list_cmd.add_argument(
        "--status",
        choices=["todo", "done"],
        default=None,
        help="Filter tasks by status.",
    )

    done_cmd = task_sub.add_parser("done", help="Mark a task as completed.")
    done_cmd.add_argument("task_id", type=int, help="Numeric task ID.")

    rm_cmd = task_sub.add_parser("rm", help="Delete a task.")
    rm_cmd.add_argument("task_id", type=int, help="Numeric task ID.")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point."""
    parser = build_parser()
    args = parser.parse_args(argv)
    config = Config.from_env()
    storage = Storage(config.db_path)

    if args.command == "task":
        if args.task_action == "add":
            task = storage.add_task(args.title, priority=args.priority)
            print(f"[{task.id}] Added ({task.priority}): {task.title}")
            return 0
        if args.task_action == "list":
            tasks = storage.list_tasks(status=args.status)
            if not tasks:
                print("No tasks found.")
                return 0
            for task in tasks:
                mark = "x" if task.status == "done" else " "
                print(f"[{mark}] #{task.id} ({task.priority}) {task.title}")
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
