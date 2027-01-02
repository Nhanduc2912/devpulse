# DevPulse 3-Month Roadmap

## Month 1: Core CLI & Productivity Modules
- [x] Core package, config, SQLite storage, and task CRUD (`task add/list/done/rm`)
- [x] Task tags, due dates, search, and priority sorting
- [x] Focus timer & Pomodoro session logging (`timer start/stop/log`)
- [x] Quick notes & markdown journal (`note add/list/search/show`)
- [x] Code snippet vault with language tags (`snippet add/list/get/rm`)

## Month 2: Analytics, Habits & Automation
- [x] Daily habit & coding streak tracker (`habit add/check/streak`)
- [x] Productivity summary & weekly stats (`stats daily/weekly/export`)
- [x] JSON / CSV / Markdown export and backup (`export --format json|csv|md`)
- [x] Shell completion & colorized table formatting utilities

## Month 3: Local Web Dashboard & Polish
- [x] Built-in HTTP server (`devpulse serve`) with REST JSON endpoints
- [x] Interactive HTML/CSS/JS dashboard for tasks, focus sessions, and streaks
- [x] Charts for daily/weekly productivity trends
- [x] Full integration tests, documentation, and v1.0.0 release polish

## Post-1.0: Editing, Filtering & Insights
- [x] Task reopen CLI, task editing (`task edit`), and overdue task filtering (`--overdue`, `tasks_overdue`)
- [x] Note and snippet editing across storage, CLI, and `PATCH` REST endpoints, plus snippet language counts
- [x] Focus session filtering, table display, and deletion (`timer rm`, `DELETE /api/timer/<id>`)
- [x] Habit uncheck (`habit uncheck`, `POST /api/habits/<id>/uncheck`) and 7-day weekly progress tracking
- [x] Multi-day `stats trends` CLI/export support and daily `summary` snapshot command
- [x] Habit editing (`habit edit`, `PATCH /api/habits/<id>`), single session lookup (`GET /api/timer/<id>`), and server error body draining
- [x] Cross-entity tag aggregation (`tags`, `GET /api/tags`) and `--table` formatting across notes, snippets, and habits
- [x] Per-task focus analytics (`stats focus`, `GET /api/stats/focus-by-task`), `task show`, and dashboard overdue/uncheck/delete controls
- [x] Task priority filtering (`task list --priority`, `GET /api/tasks?priority=`), focus session editing (`timer edit`, `PATCH /api/timer/<id>`), and single-item GET endpoints
- [x] Priority breakdown & active day streak analytics (`stats priorities`, `GET /api/stats/priorities`, `summary`), option-aware completions, focus exports, and dashboard timer task linking / vault search
- [x] Due-soon task filtering (`--due-soon`), completed task cleanup (`task clear-done`, `POST /api/tasks/clear-done`), global workspace search (`search`, `GET /api/search`), weekly habit goal progress (`stats habits`, `GET /api/stats/habits`), priority exports, and dashboard progress/CSV controls
- [x] Tag-grouped focus analytics (`stats focus --by-tag`, `GET /api/stats/focus-by-tag`), habit check-in history (`habit logs`, `GET /api/habits/<id>/logs`), entity-scoped search (`search --entity`), `stats habits` exports, `note list --search`, and dashboard task edit modal, insights panel, and snippet language filter
- [x] Cross-entity tag activity breakdown (`stats tags`, `GET /api/stats/tags`, `export_tag_breakdown`), tag renaming (`tags --rename`, `POST /api/tags/rename`), date-range filters (`--since`/`--until` on `timer list` and `habit logs`), CLI habit progress bars, and dashboard global search bar, tag activity insights, and note/snippet/habit edit modals
- [x] JSON snapshot import & dry-run restore with ID remapping (`import`, `POST /api/import`), focus session overview analytics (`stats focus --summary`, `GET /api/stats/focus-overview`, `export_focus_overview`), note/snippet `--since`/`--until` date filtering, and dashboard session edit modal, habit check-in history modal, clickable tag filters, and JSON backup import UI
- [x] Multi-day activity heatmap (`stats activity`, `GET /api/stats/activity`, `export_activity_heatmap`, 30-day dashboard grid), cross-entity tag removal (`tags --remove`, `POST /api/tags/remove`), backdated focus logging (`timer log --date`), and stopped-session cleanup (`timer clear-stopped`, `POST /api/timer/clear-stopped`)
- [x] Daily standup digest (`standup`, `GET /api/standup`, `export_standup_report`, dashboard standup modal with Markdown copy), weekday productivity breakdown (`stats weekdays`, `GET /api/stats/weekdays`, `export_weekday_breakdown`, 30-day weekday dashboard panel), session search (`timer list --search`, `GET /api/timer?search=`), session inspection (`timer show`), and untagged task filtering (`task list --untagged`, `GET /api/tasks?untagged=true`)
- [x] Period-over-period comparison (`stats compare`, `GET /api/stats/compare`, `export_period_comparison`, 7-day comparison dashboard panel), task created date-range filtering (`task list --since/--until`, `GET /api/tasks?since=&until=`, dashboard task date inputs), untagged vault filtering (`note/snippet list --untagged`, `GET /api/notes|snippets?untagged=true`, dashboard vault untagged filter), and raw snippet retrieval (`snippet get --raw`)
- [x] Backlog health & lead-time analytics (`stats backlog`, `GET /api/stats/backlog`, `export_backlog_health`, dashboard backlog health panel), unscheduled & oldest task filtering/sorting (`task list --no-due --sort oldest`, `GET /api/tasks?no_due=true&sort=oldest`), completed-task cutoff cleanup (`task clear-done --before`, `POST /api/tasks/clear-done` with `before`), and unlinked focus filtering (`timer list --unlinked`, `GET /api/timer?unlinked=true`, dashboard session link filter)
- [x] Multi-week velocity & lead-time analytics (`stats velocity`, `GET /api/stats/velocity`, `export_velocity_report`, dashboard 6-week velocity panel), due-today & stale task triage filters (`task list --due-today --stale`, `GET /api/tasks?due_today=true&stale_days=14`), focus session sorting (`timer list --sort newest|oldest|longest`, `GET /api/timer?sort=`), and pending-today habit filtering (`habit list/streak --pending`, `GET /api/habits?pending=true`, dashboard habit filter)
- [x] Focus duration tier distribution (`stats focus --distribution`, `GET /api/stats/focus-distribution`, `export_focus_distribution`, dashboard 30-day focus distribution panel), habit inspection & bulk check-in (`habit show`, `habit check-all`, `POST /api/habits/check-all`, dashboard Check All button), vault sorting (`note/snippet list --sort`, `GET /api/notes|snippets?sort=`, dashboard vault sort), completed-task date filters & sort (`task list --completed-since/--completed-until --sort completed`), and minimum session duration filtering (`timer list --min-minutes`, `GET /api/timer?min_minutes=`)
- [x] Knowledge vault statistics (`stats vault`, `GET /api/stats/vault`, `export_vault_stats`, dashboard 30-day Knowledge Vault insights card), habit bulk uncheck & search/sort (`habit uncheck-all`, `POST /api/habits/uncheck-all`, `habit list/streak --search --sort`, `GET /api/habits?search=&sort=`, dashboard habit search/sort/Uncheck All), session max-duration filtering (`timer list --max-minutes`, `GET /api/timer?max_minutes=`, dashboard session Max filter), and alphabetical task sorting (`task list --sort title`, `GET /api/tasks?sort=title`)
