# DevPulse

A lightweight, modular developer productivity CLI and local dashboard built incrementally in Python.

## Features
- **Tasks**: Manage tasks with priorities, tags, due dates, search, and sorting (`task add/list/done/rm`)
- **Focus Timer**: Start, stop, inspect, and log Pomodoro focus sessions (`timer start/stop/status/log/list`)
- **Quick Notes**: Capture tagged notes and search your markdown journal (`note add/list/search/show/rm`)
- **Snippet Vault**: Save and retrieve reusable code snippets by language and tags (`snippet add/list/get/rm`)
- **Habit Tracker**: Track daily coding habits and streaks (`habit add/list/check/streak/rm`)
- **Analytics**: View and export daily and 7-day productivity summaries (`stats daily/weekly/export`)
- **Export & Completion**: Export backups as JSON, CSV, or Markdown (`export`) and generate shell completions (`completion`)
- **Planned**: Local web dashboard and charts (see [ROADMAP.md](ROADMAP.md))

## Quick Start
```bash
python -m devpulse --help

# Tasks
python -m devpulse task add "Implement auth" --priority high --tags api,backend --due 2026-12-31
python -m devpulse task list --sort priority --table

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

# Habits & streaks
python -m devpulse habit add "Daily coding" --target 7
python -m devpulse habit check 1
python -m devpulse habit streak --table

# Productivity stats & exports
python -m devpulse stats daily
python -m devpulse stats weekly --breakdown
python -m devpulse stats export --period weekly --format md --output weekly.md
python -m devpulse export --format json --output backup.json

# Shell completion
python -m devpulse completion powershell
```

## Running Tests
```bash
python -m unittest discover -s tests -v
```
