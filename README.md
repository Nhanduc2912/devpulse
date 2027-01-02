# DevPulse

A lightweight, modular developer productivity CLI and local dashboard built incrementally in Python.

## Features
- **Tasks**: Manage tasks with priorities, tags, due dates, priority/overdue/due-today/due-soon/stale/no-due/untagged/date-range/completed-date filtering, detail inspection, editing, reopen, search, sorting (newest/oldest/priority/due/completed/title), and completed-task cleanup (`task add/list/show/edit/done/reopen/rm/clear-done`, including `--before`, `--completed-since`, `--completed-until`)
- **Focus Timer**: Start, stop, inspect (`timer show`), edit, search/filter/sort (including `--search`, `--unlinked`, `--min-minutes`, `--max-minutes`, `--sort`, `--since`/`--until`), delete, clear stopped sessions, and log current or backdated Pomodoro focus sessions (`timer start/stop/status/log/list/show/edit/rm/clear-stopped`)
- **Quick Notes**: Capture, edit, filter/sort (including `--untagged`, `--since`/`--until`, `--sort`), and search tagged notes in your markdown journal (`note add/list/search/show/edit/rm`)
- **Snippet Vault**: Save, edit, filter/sort (including `--untagged`, `--since`/`--until`, `--sort`), summarize by language, and retrieve reusable code snippets (`snippet add/list/get/edit/langs/rm`, including `snippet get --raw`)
- **Habit Tracker**: Track daily coding habits, inspect (`habit show`), edit, search/sort (`--search`, `--sort`), pending-today filtering (`--pending`), bulk check-in/uncheck (`habit check-all`, `habit uncheck-all`), date-ranged check-in history, streaks, and weekly progress (`habit add/list/show/edit/check/check-all/uncheck/uncheck-all/logs/streak/rm`)
- **Analytics, Standup, Tags, Search & Summary**: View and export daily, weekly, trend, multi-week velocity (`stats velocity`), period-over-period comparison (`stats compare`), backlog health & lead time (`stats backlog`), knowledge vault stats (`stats vault`), activity heatmap (`stats activity`), weekday breakdown (`stats weekdays`), priority breakdown, habit goal progress (with progress bars), cross-entity tag activity, focus overview & duration distribution (`stats focus --summary`, `stats focus --distribution`), and per-task or per-tag focus stats (`stats daily/weekly/trends/velocity/compare/backlog/vault/activity/weekdays/focus/priorities/habits/tags/export`), generate daily standup digests (`standup`), cross-entity tag counts, rename & removal (`tags`, `tags --rename`, `tags --remove`), entity-scoped workspace search (`search`), or a single-screen snapshot (`summary`) with active day streaks
- **Export, Import & Completion**: Export backups as JSON, CSV, or Markdown (`export`), restore or dry-run merge JSON backups with ID remapping (`import`), and generate option-aware shell completions (`completion`)
- **Local Web Dashboard**: Built-in HTTP server (`serve`) with REST JSON API, global workspace search, daily standup digest modal with Markdown copy, interactive tasks (with priority, tag/untagged, created date-range, overdue, due-today, due-soon, stale, and no-due filters, oldest/newest/priority/due/completed/title sorting, inline modal editing, and clear-done), focus timer with 30-day overview, backdated log date picker, session search, status, unlinked, min/max-minutes & sort filters, clear-stopped, task linking & session edit modal, habit check/uncheck, check-all/uncheck-all, search, sort, pending-today filter, edit modal & check-in history modal, notes/snippets search, tag/untagged, language & sort filters, edit modals & copy UI, clickable tag filtering, tag rename & removal, JSON/CSV/Markdown exports, JSON backup import, 30-day activity heatmap, weekday activity, 7-day period comparison, backlog health, 6-week velocity, 30-day focus duration distribution, and 30-day knowledge vault insights, and SVG productivity trend charts

## Quick Start
```bash
python -m devpulse --help

# Tasks
python -m devpulse task add "Implement auth" --priority high --tags api,backend --due 2026-12-31
python -m devpulse task list --sort priority --table
python -m devpulse task list --priority high
python -m devpulse task list --overdue
python -m devpulse task list --due-soon 7
python -m devpulse task list --due-today
python -m devpulse task list --stale 14
python -m devpulse task list --untagged
python -m devpulse task list --no-due --sort oldest
python -m devpulse task list --since 2026-12-01 --until 2026-12-31
python -m devpulse task list --completed-since 2026-12-01 --sort completed
python -m devpulse task list --sort title
python -m devpulse task show 1
python -m devpulse task edit 1 --priority medium --clear-due
python -m devpulse task done 1
python -m devpulse task reopen 1
python -m devpulse task clear-done --before 2026-12-01

# Focus timer
python -m devpulse timer start "Deep work" --minutes 25
python -m devpulse timer stop --completed
python -m devpulse timer log "Code review" --minutes 20 --date 2026-12-26
python -m devpulse timer list --status completed --search review --since 2026-12-01 --until 2026-12-31 --table
python -m devpulse timer list --unlinked --sort longest
python -m devpulse timer list --min-minutes 25 --max-minutes 60 --table
python -m devpulse timer show 1
python -m devpulse timer edit 1 --minutes 30 --task-id 1
python -m devpulse timer rm 1
python -m devpulse timer clear-stopped

# Quick notes
python -m devpulse note add "Architecture note" --body "Use SQLite storage." --tags arch
python -m devpulse note list --search sqlite --since 2026-12-01 --until 2026-12-31
python -m devpulse note list --untagged --sort title
python -m devpulse note edit 1 --body "Use SQLite storage with migrations."
python -m devpulse note search sqlite
python -m devpulse note show 1

# Code snippets
python -m devpulse snippet add "JSON load" --lang python --code "json.loads(raw)" --tags json
python -m devpulse snippet list --lang python --since 2026-12-01
python -m devpulse snippet list --untagged --sort language
python -m devpulse snippet langs
python -m devpulse snippet edit 1 --tags json,stdlib
python -m devpulse snippet get 1 --raw

# Habits & streaks
python -m devpulse habit add "Daily coding" --target 7
python -m devpulse habit edit 1 --target 6
python -m devpulse habit check 1
python -m devpulse habit check-all
python -m devpulse habit uncheck-all
python -m devpulse habit show 1
python -m devpulse habit uncheck 1
python -m devpulse habit logs 1 --limit 10 --since 2026-12-01 --table
python -m devpulse habit list --pending --search code --sort name
python -m devpulse habit streak --pending --sort streak --table

# Productivity stats, tags, search, summary & exports
python -m devpulse summary
python -m devpulse standup --format md
python -m devpulse tags --table
python -m devpulse tags --rename old-tag new-tag
python -m devpulse tags --remove legacy-tag
python -m devpulse search api --entity tasks --table
python -m devpulse stats daily
python -m devpulse stats weekly --breakdown
python -m devpulse stats trends --days 14 --table
python -m devpulse stats velocity --weeks 6 --table
python -m devpulse stats velocity --format md
python -m devpulse stats compare --days 7 --table
python -m devpulse stats compare --format md
python -m devpulse stats backlog --stale-days 14 --table
python -m devpulse stats backlog --format json
python -m devpulse stats vault --days 30 --table
python -m devpulse stats vault --format md
python -m devpulse stats activity --days 30 --table
python -m devpulse stats activity --format csv
python -m devpulse stats weekdays --days 30 --table
python -m devpulse stats weekdays --format md
python -m devpulse stats focus --table
python -m devpulse stats focus --by-tag --format md
python -m devpulse stats focus --summary --table
python -m devpulse stats focus --distribution --table
python -m devpulse stats priorities --table
python -m devpulse stats priorities --format csv
python -m devpulse stats habits --table
python -m devpulse stats habits --format md
python -m devpulse stats tags --table
python -m devpulse stats tags --format csv
python -m devpulse stats export --period weekly --format md --output weekly.md
python -m devpulse export --format json --output backup.json
python -m devpulse import backup.json --dry-run
python -m devpulse import backup.json

# Shell completion
python -m devpulse completion powershell

# Local web dashboard
python -m devpulse serve --host 127.0.0.1 --port 8420 --open
```

## REST API Endpoints (Dashboard Server)
- `GET /` — Interactive HTML/CSS/JS dashboard with SVG trend charts
- `GET /api/health` — Server health and version metadata
- `GET /api/summary` — Daily, weekly, task (including `tasks_overdue`, `tasks_due_soon`, and `task_completion_rate`), vault, `habits_on_track`, `active_day_streak`, and active timer overview
- `GET /api/standup` (supports `?date=`) — Daily standup digest JSON and rendered Markdown (`completed_yesterday`, `completed_today`, `overdue_tasks`, `planned_tasks`, `pending_habits`, `markdown`)
- `GET /api/stats/daily`, `GET /api/stats/weekly`, `GET /api/stats/trends?days=14`, `GET /api/stats/velocity?weeks=6`, `GET /api/stats/compare?days=7`, `GET /api/stats/backlog?stale_days=14`, `GET /api/stats/vault?days=30`, `GET /api/stats/activity?days=30`, `GET /api/stats/weekdays?days=30`, `GET /api/stats/focus-by-task`, `GET /api/stats/focus-by-tag`, `GET /api/stats/focus-overview`, `GET /api/stats/focus-distribution`, `GET /api/stats/priorities`, `GET /api/stats/habits`, `GET /api/stats/tags` — Productivity metrics, trend series, multi-week velocity & lead time, period-over-period comparison, backlog health & lead time, knowledge vault totals & language share, 30-day activity heatmap, weekday activity breakdown, per-task/per-tag focus totals, aggregate focus overview, focus duration tier distribution, priority breakdown, weekly habit goal progress, and cross-entity tag activity breakdown
- `GET /api/tags` (supports `?entity=all|tasks|notes|snippets`), `POST /api/tags/rename`, `POST /api/tags/remove` — Cross-entity tag usage counts, tag renaming, and tag removal
- `GET /api/search?q=<query>` (supports `&entity=all|tasks|notes|snippets|habits`) — Unified or entity-scoped search across tasks, notes, snippets, and habits
- `GET /api/tasks` (supports `?status=`, `?priority=`, `?tag=`, `?untagged=true`, `?search=`, `?sort=newest|oldest|priority|due|completed|title`, `?since=`, `?until=`, `?completed_since=`, `?completed_until=`, `?overdue=true`, `?due_today=true`, `?due_within=<days>`, `?stale_days=<days>`, `?no_due=true`), `GET /api/tasks/<id>`, `POST /api/tasks`, `POST /api/tasks/clear-done` (supports optional `{"before": "YYYY-MM-DD"}`), `PATCH /api/tasks/<id>`, `POST /api/tasks/<id>/done`, `POST /api/tasks/<id>/reopen`, `DELETE /api/tasks/<id>`
- `GET /api/timer` (supports `?status=`, `?task_id=`, `?unlinked=true`, `?search=`, `?sort=newest|oldest|longest`, `?min_minutes=`, `?max_minutes=`, `?since=`, `?until=`, `?limit=`), `GET /api/timer/<id>`, `POST /api/timer/start`, `POST /api/timer/stop`, `POST /api/timer/log` (supports optional `date`), `POST /api/timer/clear-stopped`, `PATCH /api/timer/<id>`, `DELETE /api/timer/<id>`
- `GET /api/habits` (supports `?pending=true`, `?as_of=`, `?search=`, `?sort=id|newest|name|target|streak`), `GET /api/habits/<id>`, `GET /api/habits/<id>/logs` (supports `?limit=`, `?since=`, `?until=`), `POST /api/habits`, `POST /api/habits/check-all`, `POST /api/habits/uncheck-all`, `PATCH /api/habits/<id>`, `POST /api/habits/<id>/check`, `POST /api/habits/<id>/uncheck`, `DELETE /api/habits/<id>`
- `GET /api/notes` (supports `?tag=`, `?untagged=true`, `?search=`, `?sort=newest|oldest|title`, `?since=`, `?until=`), `GET /api/notes/<id>`, `POST /api/notes`, `PATCH /api/notes/<id>`, `DELETE /api/notes/<id>`
- `GET /api/snippets` (supports `?lang=`, `?tag=`, `?untagged=true`, `?search=`, `?sort=newest|oldest|title|language`, `?since=`, `?until=`), `GET /api/snippets/<id>`, `GET /api/snippets/languages`, `POST /api/snippets`, `PATCH /api/snippets/<id>`, `DELETE /api/snippets/<id>`
- `GET /api/export?format=json|csv|md`, `POST /api/import` — Download snapshot backups or restore/dry-run merge JSON snapshots with ID remapping

## Running Tests
```bash
python -m unittest discover -s tests -v
```
