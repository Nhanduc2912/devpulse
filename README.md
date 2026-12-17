# DevPulse

A lightweight, modular developer productivity CLI and local dashboard built incrementally in Python.

## Features
- **Tasks**: Manage tasks with priorities, tags, due dates, search, and sorting (`task add/list/done/rm`)
- **Focus Timer**: Start, stop, inspect, and log Pomodoro focus sessions (`timer start/stop/status/log/list`)
- **Quick Notes**: Capture tagged notes and search your markdown journal (`note add/list/search/show/rm`)
- **Snippet Vault**: Save and retrieve reusable code snippets by language and tags (`snippet add/list/get/rm`)
- **Planned**: Habit streaks, productivity analytics, exports, and local web dashboard (see [ROADMAP.md](ROADMAP.md))

## Quick Start
```bash
python -m devpulse --help

# Tasks
python -m devpulse task add "Implement auth" --priority high --tags api,backend --due 2026-12-31
python -m devpulse task list --sort priority

# Focus timer
python -m devpulse timer start "Deep work" --minutes 25
python -m devpulse timer stop --completed
python -m devpulse timer log "Code review" --minutes 20

# Quick notes
python -m devpulse note add "Architecture note" --body "Use SQLite storage." --tags arch
python -m devpulse note search sqlite
python -m devpulse note show 1

# Code snippets
python -m devpulse snippet add "JSON load" --lang python --code "json.loads(raw)" --tags json
python -m devpulse snippet list --lang python
python -m devpulse snippet get 1
```

## Running Tests
```bash
python -m unittest discover -s tests -v
```
