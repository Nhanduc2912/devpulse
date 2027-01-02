"""Unit tests for DevPulse shell completion generation."""

from __future__ import annotations

import unittest

from devpulse.cli import build_parser
from devpulse.completion import extract_command_tree, generate_completion


class CompletionTests(unittest.TestCase):
    def test_extract_command_tree_includes_all_modules(self) -> None:
        parser = build_parser()
        subcommands, options = extract_command_tree(parser)
        for cmd in (
            "task",
            "timer",
            "note",
            "snippet",
            "habit",
            "stats",
            "export",
            "import",
            "completion",
            "serve",
            "summary",
            "standup",
            "tags",
            "search",
        ):
            self.assertIn(cmd, subcommands)
        self.assertIn("streak", subcommands["habit"])
        self.assertIn("edit", subcommands["habit"])
        self.assertIn("logs", subcommands["habit"])
        self.assertIn("show", subcommands["task"])
        self.assertIn("clear-done", subcommands["task"])
        self.assertIn("--priority", options["task:list"])
        self.assertIn("--due-soon", options["task:list"])
        self.assertIn("--untagged", options["task:list"])
        self.assertIn("--no-due", options["task:list"])
        self.assertIn("--due-today", options["task:list"])
        self.assertIn("--stale", options["task:list"])
        self.assertIn("--before", options["task:clear-done"])
        self.assertIn("--unlinked", options["timer:list"])
        self.assertIn("--sort", options["timer:list"])
        self.assertIn("--pending", options["habit:list"])
        self.assertIn("--pending", options["habit:streak"])
        self.assertIn("--since", options["task:list"])
        self.assertIn("backlog", subcommands["stats"])
        self.assertIn("--stale-days", options["stats:backlog"])
        self.assertIn("velocity", subcommands["stats"])
        self.assertIn("--weeks", options["stats:velocity"])
        self.assertIn("--search", options["note:list"])
        self.assertIn("--since", options["note:list"])
        self.assertIn("--untagged", options["note:list"])
        self.assertIn("--since", options["snippet:list"])
        self.assertIn("--untagged", options["snippet:list"])
        self.assertIn("--raw", options["snippet:get"])
        self.assertIn("compare", subcommands["stats"])
        self.assertIn("--format", options["stats:compare"])
        self.assertIn("edit", subcommands["timer"])
        self.assertIn("show", subcommands["timer"])
        self.assertIn("clear-stopped", subcommands["timer"])
        self.assertIn("--search", options["timer:list"])
        self.assertIn("--date", options["timer:log"])
        self.assertIn("trends", subcommands["stats"])
        self.assertIn("weekly", subcommands["stats"])
        self.assertIn("focus", subcommands["stats"])
        self.assertIn("--by-tag", options["stats:focus"])
        self.assertIn("--summary", options["stats:focus"])
        self.assertIn("--distribution", options["stats:focus"])
        self.assertIn("--completed-since", options["task:list"])
        self.assertIn("--min-minutes", options["timer:list"])
        self.assertIn("--max-minutes", options["timer:list"])
        self.assertIn("--sort", options["note:list"])
        self.assertIn("--sort", options["snippet:list"])
        self.assertIn("show", subcommands["habit"])
        self.assertIn("check-all", subcommands["habit"])
        self.assertIn("uncheck-all", subcommands["habit"])
        self.assertIn("--search", options["habit:list"])
        self.assertIn("--sort", options["habit:list"])
        self.assertIn("--search", options["habit:streak"])
        self.assertIn("--sort", options["habit:streak"])
        self.assertIn("vault", subcommands["stats"])
        self.assertIn("--format", options["stats:vault"])
        self.assertIn("--dry-run", options["import"])
        self.assertIn("priorities", subcommands["stats"])
        self.assertIn("habits", subcommands["stats"])
        self.assertIn("tags", subcommands["stats"])
        self.assertIn("activity", subcommands["stats"])
        self.assertIn("weekdays", subcommands["stats"])
        self.assertIn("--format", options["stats:habits"])
        self.assertIn("--format", options["stats:priorities"])
        self.assertIn("--format", options["stats:tags"])
        self.assertIn("--format", options["stats:activity"])
        self.assertIn("--format", options["stats:weekdays"])
        self.assertIn("--since", options["timer:list"])
        self.assertIn("--since", options["habit:logs"])
        self.assertIn("--format", options["export"])
        self.assertIn("--port", options["serve"])
        self.assertIn("--host", options["serve"])
        self.assertIn("--date", options["summary"])
        self.assertIn("--json", options["summary"])
        self.assertIn("--date", options["standup"])
        self.assertIn("--format", options["standup"])
        self.assertIn("--entity", options["tags"])
        self.assertIn("--rename", options["tags"])
        self.assertIn("--remove", options["tags"])
        self.assertIn("--table", options["tags"])
        self.assertIn("--entity", options["search"])
        self.assertIn("--json", options["search"])

    def test_generate_completion_for_supported_shells(self) -> None:
        parser = build_parser()
        bash_script = generate_completion(parser, "bash")
        self.assertIn("complete -F _devpulse_completions devpulse", bash_script)
        self.assertIn("habit)", bash_script)
        self.assertIn("task:list)", bash_script)
        self.assertIn("--priority", bash_script)

        zsh_script = generate_completion(parser, "zsh")
        self.assertIn("#compdef devpulse", zsh_script)
        self.assertIn("stats)", zsh_script)
        self.assertIn("task:list)", zsh_script)
        self.assertIn("--overdue", zsh_script)

        ps_script = generate_completion(parser, "powershell")
        self.assertIn("Register-ArgumentCompleter", ps_script)
        self.assertIn("'habit'", ps_script)
        self.assertIn("'task:list'", ps_script)
        self.assertIn("'--priority'", ps_script)

        with self.assertRaises(ValueError):
            generate_completion(parser, "fish")


if __name__ == "__main__":
    unittest.main()
