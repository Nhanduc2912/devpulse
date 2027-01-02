"use strict";

const SVG_NS = "http://www.w3.org/2000/svg";

const METRIC_LABELS = {
  focus_minutes: { label: "Focus minutes", unit: "m" },
  tasks_completed: { label: "Tasks completed", unit: "" },
  habit_checkins: { label: "Habit check-ins", unit: "" },
  notes_created: { label: "Notes created", unit: "" },
  snippets_created: { label: "Snippets created", unit: "" },
};

const state = {
  activeTimer: null,
  timerIntervalId: null,
  trends: null,
};

function $(id) {
  return document.getElementById(id);
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) {
    node.className = className;
  }
  if (text !== undefined && text !== null) {
    node.textContent = String(text);
  }
  return node;
}

function renderEmptyState(list, message) {
  const empty = el("li", "item-row");
  empty.appendChild(el("p", "muted", message));
  list.replaceChildren(empty);
}

function createSummaryListItem(title, meta) {
  const li = el("li", "item-row");
  const main = el("div", "item-main");
  main.append(el("p", "item-title", title), el("p", "item-meta", meta));
  li.appendChild(main);
  return li;
}

function createProgressListItem({ title, meta, value, max, ariaLabel }) {
  const li = createSummaryListItem(title, meta);
  const progress = el("progress", "habit-progress");
  progress.max = max;
  progress.value = value;
  progress.setAttribute("aria-label", ariaLabel);
  li.firstElementChild.appendChild(progress);
  return li;
}

function createActionButton(label, className, ariaLabel, onClick) {
  const btn = el("button", className, label);
  btn.type = "button";
  if (ariaLabel) {
    btn.setAttribute("aria-label", ariaLabel);
  }
  btn.addEventListener("click", onClick);
  return btn;
}

function createDeleteButton({ url, ariaLabel, feedback, label = "Delete" }) {
  return createActionButton(label, "btn btn-danger btn-sm", ariaLabel, async () => {
    try {
      await apiRequest(url, { method: "DELETE" });
      setFeedback(feedback);
      await refreshWorkspace();
    } catch (err) {
      setFeedback(err.message, true);
    }
  });
}

function populateSelectOptions(
  select,
  defaultLabel,
  items,
  getValue,
  getLabel,
  extraOptions = []
) {
  if (!select) return;
  const previous = select.value;
  const options = [el("option", "", defaultLabel)];
  options[0].value = "";
  extraOptions.forEach(({ value, label }) => {
    const opt = el("option", "", label);
    opt.value = value;
    options.push(opt);
  });
  items.forEach((item) => {
    const opt = el("option", "", getLabel(item));
    opt.value = String(getValue(item));
    options.push(opt);
  });
  select.replaceChildren(...options);
  const validExtras = extraOptions.some((opt) => opt.value === previous);
  if (
    previous &&
    (validExtras || items.some((item) => String(getValue(item)) === previous))
  ) {
    select.value = previous;
  }
}

function setFeedback(message, isError = false) {
  const box = $("live-feedback");
  if (!box) return;
  box.textContent = message;
  box.style.color = isError ? "var(--danger)" : "var(--brand)";
}

async function copyTextToClipboard(text, successMessage, errorFallback) {
  try {
    if (!navigator.clipboard || !navigator.clipboard.writeText) {
      throw new Error("Clipboard API unavailable.");
    }
    await navigator.clipboard.writeText(text);
    setFeedback(successMessage);
  } catch (err) {
    setFeedback((err && err.message) || errorFallback, true);
  }
}

async function apiRequest(url, options = {}) {
  const init = {
    method: options.method || "GET",
    headers: { Accept: "application/json" },
  };
  if (options.body !== undefined) {
    init.headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(options.body);
  }
  const resp = await fetch(url, init);
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    throw new Error(data.error || `Request failed (${resp.status})`);
  }
  return data;
}

function formatClock(totalSeconds) {
  const safe = Math.max(0, Math.floor(totalSeconds));
  const mins = String(Math.floor(safe / 60)).padStart(2, "0");
  const secs = String(safe % 60).padStart(2, "0");
  return `${mins}:${secs}`;
}

function updateActiveTimerClock() {
  const clockEl = $("active-timer-elapsed");
  if (!clockEl || !state.activeTimer) return;
  const startedMs = Date.parse(state.activeTimer.started_at);
  if (Number.isNaN(startedMs)) {
    clockEl.textContent = `${state.activeTimer.duration_minutes}m target`;
    return;
  }
  const elapsedSeconds = Math.max(0, Math.floor((Date.now() - startedMs) / 1000));
  clockEl.textContent = `${formatClock(elapsedSeconds)} / ${state.activeTimer.duration_minutes}m`;
}

function renderSummary(summary) {
  const counts = summary.counts || {};
  const daily = summary.daily || {};
  const weekly = summary.weekly || {};

  const overdueCount = counts.tasks_overdue ?? 0;
  const dueSoonCount = counts.tasks_due_soon ?? 0;
  const doneCount = counts.tasks_done ?? 0;
  const rate = counts.task_completion_rate ?? 0;
  const habitsOnTrack = counts.habits_on_track ?? 0;
  $("kpi-tasks-open").textContent = String(counts.tasks_open ?? 0);
  $("kpi-tasks-done").textContent = `${doneCount} completed (${rate}%) · ${overdueCount} overdue · ${dueSoonCount} due soon`;
  $("kpi-focus-today").textContent = `${daily.focus_minutes ?? 0}m`;
  $("kpi-focus-week").textContent = `${weekly.focus_minutes ?? 0}m this week`;
  $("kpi-top-streak").textContent = `${summary.top_streak ?? 0}d`;
  $("kpi-habits-count").textContent = `${habitsOnTrack}/${counts.habits ?? 0} on track · ${summary.active_day_streak ?? 0}d active streak`;
  const vaultTotal = (counts.notes ?? 0) + (counts.snippets ?? 0);
  $("kpi-vault-total").textContent = String(vaultTotal);
  $("kpi-vault-detail").textContent = `${counts.notes ?? 0} notes, ${counts.snippets ?? 0} snippets`;
}

function renderTasks(tasks) {
  const list = $("task-list");
  $("task-count-badge").textContent = String(tasks.length);
  if (tasks.length === 0) {
    renderEmptyState(list, "No tasks match the current filter.");
    return;
  }

  const rows = tasks.map((task) => {
    const li = el("li", `item-row${task.status === "done" ? " is-done" : ""}`);
    const main = el("div", "item-main");
    const title = el("p", "item-title");
    const pill = el("span", `priority-pill priority-${task.priority}`, task.priority);
    title.append(pill, document.createTextNode(task.title));

    const metaParts = [`#${task.id}`];
    if (task.tags && task.tags.length > 0) {
      metaParts.push(`[${task.tags.join(", ")}]`);
    }
    if (task.due_date) {
      metaParts.push(`due ${task.due_date}`);
    }
    const meta = el("p", "item-meta", metaParts.join(" · "));
    main.append(title, meta);

    const actions = el("div", "button-row");
    actions.appendChild(
      createActionButton(
        "Edit",
        "btn btn-secondary btn-sm",
        `Edit task ${task.title}`,
        () => openTaskEditDialog(task)
      )
    );

    if (task.status !== "done") {
      actions.appendChild(
        createActionButton(
          "Complete",
          "btn btn-secondary btn-sm",
          `Complete task ${task.title}`,
          async () => {
            try {
              await apiRequest(`/api/tasks/${task.id}/done`, { method: "POST" });
              setFeedback(`Completed task "${task.title}".`);
              await refreshWorkspace();
            } catch (err) {
              setFeedback(err.message, true);
            }
          }
        )
      );
    } else {
      actions.appendChild(
        createActionButton(
          "Reopen",
          "btn btn-secondary btn-sm",
          `Reopen task ${task.title}`,
          async () => {
            try {
              await apiRequest(`/api/tasks/${task.id}/reopen`, { method: "POST" });
              setFeedback(`Reopened task "${task.title}".`);
              await refreshWorkspace();
            } catch (err) {
              setFeedback(err.message, true);
            }
          }
        )
      );
    }

    actions.appendChild(
      createDeleteButton({
        url: `/api/tasks/${task.id}`,
        ariaLabel: `Delete task ${task.title}`,
        feedback: `Deleted task "${task.title}".`,
      })
    );

    li.append(main, actions);
    return li;
  });

  list.replaceChildren(...rows);
}

function renderTimer(timerData) {
  const active = timerData.active || null;
  state.activeTimer = active;
  if (state.timerIntervalId !== null) {
    window.clearInterval(state.timerIntervalId);
    state.timerIntervalId = null;
  }

  const activeBox = $("active-timer-box");
  const startForm = $("timer-start-form");
  const badge = $("timer-state-badge");

  if (active) {
    activeBox.hidden = false;
    startForm.hidden = true;
    badge.textContent = "Running";
    $("active-timer-label").textContent = active.task_id
      ? `${active.label} (task #${active.task_id})`
      : active.label;
    updateActiveTimerClock();
    state.timerIntervalId = window.setInterval(updateActiveTimerClock, 1000);
  } else {
    activeBox.hidden = true;
    startForm.hidden = false;
    badge.textContent = "Idle";
  }

  const sessionList = $("session-list");
  const sessions = timerData.sessions || [];
  if (sessions.length === 0) {
    renderEmptyState(sessionList, "No focus sessions logged yet.");
    return;
  }

  const items = sessions.slice(0, 6).map((session) => {
    const li = el("li", "item-row");
    const main = el("div", "item-main");
    const taskPart = session.task_id ? ` · task #${session.task_id}` : "";
    main.append(
      el("p", "item-title", session.label),
      el("p", "item-meta", `${session.duration_minutes}m · ${session.status}${taskPart}`)
    );
    li.append(main);
    if (session.status !== "running") {
      const actions = el("div", "button-row");
      actions.append(
        createActionButton(
          "Edit",
          "btn btn-secondary btn-sm",
          `Edit focus session ${session.label}`,
          () => openSessionEditDialog(session)
        ),
        createDeleteButton({
          url: `/api/timer/${session.id}`,
          ariaLabel: `Delete focus session ${session.label}`,
          feedback: `Deleted session "${session.label}".`,
        })
      );
      li.appendChild(actions);
    }
    return li;
  });
  sessionList.replaceChildren(...items);
}

function renderHabits(habits) {
  const list = $("habit-list");
  $("habit-count-badge").textContent = String(habits.length);
  if (habits.length === 0) {
    renderEmptyState(list, "No habits tracked yet.");
    return;
  }

  const items = habits.map((habit) => {
    const weeklyCheckins = habit.weekly_checkins ?? 0;
    const streakLabel = `${habit.current_streak}d streak (best ${habit.longest_streak}d · ${habit.total_checkins} total)`;
    const weekLabel = `${weeklyCheckins}/${habit.target_per_week} this week`;
    const li = createProgressListItem({
      title: habit.name,
      meta: `${streakLabel} · ${weekLabel}`,
      value: Math.min(weeklyCheckins, habit.target_per_week),
      max: habit.target_per_week,
      ariaLabel: `${habit.name} weekly goal ${weekLabel}`,
    });

    const actions = el("div", "button-row");
    const checkedToday = Boolean(habit.checked_today);
    const checkBtn = createActionButton(
      checkedToday ? "Uncheck" : "Check In",
      `btn btn-sm ${checkedToday ? "btn-secondary" : "btn-primary"}`,
      `${checkedToday ? "Uncheck" : "Check in"} habit ${habit.name}`,
      async () => {
        try {
          const action = checkedToday ? "/uncheck" : "/check";
          await apiRequest(`/api/habits/${habit.id}${action}`, {
            method: "POST",
            body: {},
          });
          setFeedback(
            checkedToday
              ? `Unchecked "${habit.name}" for today.`
              : `Checked in "${habit.name}".`
          );
          await refreshWorkspace();
        } catch (err) {
          setFeedback(err.message, true);
        }
      }
    );

    const logsBtn = createActionButton(
      "History",
      "btn btn-secondary btn-sm",
      `View check-in history for ${habit.name}`,
      () => {
        openHabitLogsDialog(habit).catch((err) => setFeedback(err.message, true));
      }
    );

    const editBtn = createActionButton(
      "Edit",
      "btn btn-secondary btn-sm",
      `Edit habit ${habit.name}`,
      () => openHabitEditDialog(habit)
    );

    const delBtn = createDeleteButton({
      url: `/api/habits/${habit.id}`,
      ariaLabel: `Delete habit ${habit.name}`,
      feedback: `Removed habit "${habit.name}".`,
      label: "Remove",
    });

    actions.append(checkBtn, logsBtn, editBtn, delBtn);
    li.appendChild(actions);
    return li;
  });
  list.replaceChildren(...items);
}

function svgEl(tag, attrs = {}, text) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [key, val] of Object.entries(attrs)) {
    node.setAttribute(key, String(val));
  }
  if (text !== undefined && text !== null) {
    node.textContent = String(text);
  }
  return node;
}

function renderTrendChart(trendData) {
  const container = $("trend-chart-container");
  const summaryRow = $("trend-summary-row");
  const rangeLabel = $("trend-range-label");
  const metricKey = $("trend-metric").value;
  const meta = METRIC_LABELS[metricKey] || METRIC_LABELS.focus_minutes;
  const days = (trendData && trendData.days) || [];

  rangeLabel.textContent = `${trendData.start_date} to ${trendData.end_date} (${trendData.window_days} days)`;

  if (days.length === 0) {
    container.replaceChildren(el("p", "muted", "No trend data available."));
    summaryRow.replaceChildren();
    return;
  }

  const values = days.map((d) => Number(d[metricKey] || 0));
  const maxVal = Math.max(1, ...values);
  const totalVal = values.reduce((acc, v) => acc + v, 0);
  const avgVal = (totalVal / values.length).toFixed(1);
  const peakVal = Math.max(...values);

  const width = 760;
  const height = 220;
  const padLeft = 42;
  const padRight = 16;
  const padTop = 18;
  const padBottom = 34;
  const plotW = width - padLeft - padRight;
  const plotH = height - padTop - padBottom;

  const svg = svgEl("svg", {
    viewBox: `0 0 ${width} ${height}`,
    role: "img",
    "aria-label": `${meta.label} trend chart over ${days.length} days`,
  });
  svg.appendChild(
    svgEl(
      "title",
      {},
      `${meta.label}: total ${totalVal}${meta.unit}, average ${avgVal}${meta.unit} per day`
    )
  );

  // Horizontal reference grid lines (0, 50%, 100%)
  [0, 0.5, 1].forEach((ratio) => {
    const y = padTop + plotH * (1 - ratio);
    svg.appendChild(
      svgEl("line", {
        x1: padLeft,
        y1: y.toFixed(1),
        x2: width - padRight,
        y2: y.toFixed(1),
        class: "chart-grid-line",
      })
    );
    const tickVal = Math.round(maxVal * ratio);
    svg.appendChild(
      svgEl(
        "text",
        {
          x: padLeft - 8,
          y: (y + 4).toFixed(1),
          "text-anchor": "end",
          class: "chart-axis-text",
        },
        `${tickVal}${meta.unit}`
      )
    );
  });

  const step = plotW / days.length;
  const barW = Math.max(6, Math.min(34, step * 0.62));
  const linePoints = [];
  const labelStride = days.length > 16 ? 4 : days.length > 10 ? 2 : 1;

  days.forEach((day, idx) => {
    const val = values[idx];
    const barH = (val / maxVal) * plotH;
    const cx = padLeft + idx * step + step / 2;
    const x = cx - barW / 2;
    const y = padTop + plotH - barH;
    linePoints.push(`${cx.toFixed(1)},${y.toFixed(1)}`);

    const rect = svgEl("rect", {
      x: x.toFixed(1),
      y: y.toFixed(1),
      width: barW.toFixed(1),
      height: Math.max(2, barH).toFixed(1),
      rx: 4,
      class: val > 0 ? "chart-bar" : "chart-bar is-zero",
    });
    rect.appendChild(
      svgEl("title", {}, `${day.date}: ${val}${meta.unit} (${meta.label})`)
    );
    svg.appendChild(rect);

    if (idx % labelStride === 0 || idx === days.length - 1) {
      svg.appendChild(
        svgEl(
          "text",
          {
            x: cx.toFixed(1),
            y: height - 10,
            "text-anchor": "middle",
            class: "chart-axis-text",
          },
          day.date.slice(5)
        )
      );
    }
  });

  svg.appendChild(
    svgEl("polyline", {
      fill: "none",
      points: linePoints.join(" "),
      class: "chart-trend-line",
    })
  );

  container.replaceChildren(svg);
  summaryRow.replaceChildren(
    el("span", "", `Total: ${totalVal}${meta.unit}`),
    el("span", "", `Daily avg: ${avgVal}${meta.unit}`),
    el("span", "", `Peak day: ${peakVal}${meta.unit}`)
  );
}

function renderActivityHeatmap(activityData) {
  const grid = $("activity-heatmap-grid");
  const meta = $("activity-heatmap-meta");
  if (!grid || !meta) return;
  const items = (activityData && activityData.items) || [];
  if (items.length === 0) {
    meta.textContent = "No activity data.";
    grid.replaceChildren();
    return;
  }
  const activeDays = items.filter((d) => d.total_events > 0).length;
  const totalEvents = items.reduce((acc, d) => acc + Number(d.total_events || 0), 0);
  meta.textContent = `${activeDays}/${items.length} active days · ${totalEvents} events`;
  const cells = items.map((day) => {
    const cell = el("div", "heatmap-cell");
    const label = `${day.date}: ${day.total_events} events (${day.focus_minutes}m focus, ${day.tasks_completed} tasks, ${day.habit_checkins} habits)`;
    cell.dataset.level = String(day.level || 0);
    cell.title = label;
    cell.setAttribute("role", "listitem");
    cell.setAttribute("aria-label", label);
    return cell;
  });
  grid.replaceChildren(...cells);
}

function renderNotes(notes) {
  const list = $("note-list");
  if (notes.length === 0) {
    renderEmptyState(list, "No notes saved yet.");
    return;
  }

  const items = notes.slice(0, 12).map((note) => {
    const li = el("li", "item-row");
    const main = el("div", "item-main");
    const tagMeta = note.tags && note.tags.length ? ` [${note.tags.join(", ")}]` : "";
    main.append(
      el("p", "item-title", `${note.title}${tagMeta}`),
      el("p", "item-meta", note.body || "No body text.")
    );
    const actions = el("div", "button-row");
    actions.append(
      createActionButton(
        "Edit",
        "btn btn-secondary btn-sm",
        `Edit note ${note.title}`,
        () => openNoteEditDialog(note)
      ),
      createDeleteButton({
        url: `/api/notes/${note.id}`,
        ariaLabel: `Delete note ${note.title}`,
        feedback: `Deleted note "${note.title}".`,
      })
    );
    li.append(main, actions);
    return li;
  });
  list.replaceChildren(...items);
}

function renderSnippets(snippets) {
  const list = $("snippet-list");
  if (snippets.length === 0) {
    renderEmptyState(list, "No snippets saved yet.");
    return;
  }

  const items = snippets.slice(0, 12).map((snippet) => {
    const li = el("li", "item-row");
    const main = el("div", "item-main");
    const tagMeta =
      snippet.tags && snippet.tags.length ? ` · [${snippet.tags.join(", ")}]` : "";
    main.append(
      el("p", "item-title", `${snippet.title} (${snippet.language}${tagMeta})`),
      el("pre", "code-preview", snippet.code)
    );
    const actions = el("div", "button-row");
    const editBtn = createActionButton(
      "Edit",
      "btn btn-secondary btn-sm",
      `Edit snippet ${snippet.title}`,
      () => openSnippetEditDialog(snippet)
    );

    const copyBtn = createActionButton(
      "Copy",
      "btn btn-secondary btn-sm",
      `Copy snippet ${snippet.title}`,
      () =>
        copyTextToClipboard(
          snippet.code,
          `Copied snippet "${snippet.title}".`,
          "Unable to copy snippet."
        )
    );

    const delBtn = createDeleteButton({
      url: `/api/snippets/${snippet.id}`,
      ariaLabel: `Delete snippet ${snippet.title}`,
      feedback: `Deleted snippet "${snippet.title}".`,
    });
    actions.append(editBtn, copyBtn, delBtn);
    li.append(main, actions);
    return li;
  });
  list.replaceChildren(...items);
}

async function loadTrends() {
  const days = Number($("trend-days").value || 14);
  const trends = await apiRequest(`/api/stats/trends?days=${days}`);
  state.trends = trends;
  renderTrendChart(trends);
}

function appendTagFilterParams(params, tag) {
  if (tag === "__untagged__") {
    params.set("untagged", "true");
  } else if (tag) {
    params.set("tag", tag);
  }
}

function buildQueryPath(basePath, params) {
  const query = params.toString();
  return query ? `${basePath}?${query}` : basePath;
}

function formatSignedDelta(value, suffix = "") {
  return `${value > 0 ? "+" : ""}${value}${suffix}`;
}

function formatOptionalDays(days) {
  return days !== null && days !== undefined ? `${days}d` : "-";
}

const TASK_STATUS_FILTER_PARAMS = {
  overdue: ["overdue", "true"],
  due_today: ["due_today", "true"],
  due_soon: ["due_within", "7"],
  stale: ["stale_days", "14"],
  no_due: ["no_due", "true"],
};

async function loadTasks() {
  const params = new URLSearchParams();
  const status = $("task-status-filter").value;
  const priority = $("task-priority-filter").value;
  const tag = $("task-tag-filter") ? $("task-tag-filter").value : "";
  const search = $("task-search").value.trim();
  const sort = $("task-sort").value;
  const since = $("task-since-filter") ? $("task-since-filter").value : "";
  const until = $("task-until-filter") ? $("task-until-filter").value : "";
  if (TASK_STATUS_FILTER_PARAMS[status]) {
    const [key, val] = TASK_STATUS_FILTER_PARAMS[status];
    params.set(key, val);
  } else if (status) {
    params.set("status", status);
  }
  if (priority) params.set("priority", priority);
  appendTagFilterParams(params, tag);
  if (search) params.set("search", search);
  if (sort) params.set("sort", sort);
  if (since) params.set("since", since);
  if (until) params.set("until", until);
  const data = await apiRequest(buildQueryPath("/api/tasks", params));
  renderTasks(data.tasks || []);
}

function populateTimerTasks(tasks) {
  [$("timer-task-select"), $("edit-session-task")].forEach((select) => {
    populateSelectOptions(
      select,
      "None",
      tasks,
      (task) => task.id,
      (task) => `#${task.id} ${task.title}`
    );
  });
}

function renderFocusOverview(overview) {
  const target = $("focus-overview-meta");
  if (!target || !overview) return;
  target.textContent = `30d: ${overview.completed_sessions} completed · ${overview.total_minutes}m total · avg ${overview.average_minutes}m · longest ${overview.longest_minutes}m`;
}

function buildTimerQueryUrl() {
  const params = new URLSearchParams({ limit: "6" });
  const status = $("session-status-filter") ? $("session-status-filter").value : "";
  const linkFilter = $("session-link-filter") ? $("session-link-filter").value : "";
  const sort = $("session-sort") ? $("session-sort").value : "";
  const minMinutes = $("session-min-minutes") ? $("session-min-minutes").value : "";
  const maxMinutes = $("session-max-minutes") ? $("session-max-minutes").value : "";
  const search = $("session-search") ? $("session-search").value.trim() : "";
  if (status) params.set("status", status);
  if (linkFilter === "unlinked") params.set("unlinked", "true");
  if (sort) params.set("sort", sort);
  if (minMinutes) params.set("min_minutes", minMinutes);
  if (maxMinutes) params.set("max_minutes", maxMinutes);
  if (search) params.set("search", search);
  return buildQueryPath("/api/timer", params);
}

function buildHabitQueryUrl() {
  const params = new URLSearchParams();
  const status = $("habit-status-filter") ? $("habit-status-filter").value : "";
  const search = $("habit-search") ? $("habit-search").value.trim() : "";
  const sort = $("habit-sort") ? $("habit-sort").value : "";
  if (status === "pending") params.set("pending", "true");
  if (search) params.set("search", search);
  if (sort && sort !== "id") params.set("sort", sort);
  return buildQueryPath("/api/habits", params);
}

async function loadHabits() {
  const habitsData = await apiRequest(buildHabitQueryUrl());
  renderHabits(habitsData.habits || []);
}

async function loadTimer() {
  const timerData = await apiRequest(buildTimerQueryUrl());
  renderTimer(timerData);
}

async function loadVault() {
  const search = $("vault-search") ? $("vault-search").value.trim() : "";
  const lang = $("snippet-lang-filter") ? $("snippet-lang-filter").value : "";
  const tag = $("vault-tag-filter") ? $("vault-tag-filter").value : "";
  const sort = $("vault-sort") ? $("vault-sort").value : "";
  const noteParams = new URLSearchParams();
  if (search) noteParams.set("search", search);
  if (sort) noteParams.set("sort", sort);
  appendTagFilterParams(noteParams, tag);
  const snipParams = new URLSearchParams(noteParams);
  if (lang) snipParams.set("lang", lang);
  const [notesData, snippetsData] = await Promise.all([
    apiRequest(buildQueryPath("/api/notes", noteParams)),
    apiRequest(buildQueryPath("/api/snippets", snipParams)),
  ]);
  renderNotes(notesData.notes || []);
  renderSnippets(snippetsData.snippets || []);
}

function populateTagFilters(tags) {
  const untaggedOption = [{ value: "__untagged__", label: "Untagged" }];
  [$("task-tag-filter"), $("vault-tag-filter")].forEach((select) => {
    populateSelectOptions(
      select,
      "All tags",
      tags,
      (entry) => entry.tag,
      (entry) => `${entry.tag} (${entry.count})`,
      untaggedOption
    );
  });
}

function populateSnippetLanguages(languages) {
  populateSelectOptions(
    $("snippet-lang-filter"),
    "All languages",
    languages,
    (entry) => entry.language,
    (entry) => `${entry.language} (${entry.count})`
  );
}

function renderPriorityInsights(priorities) {
  const prioList = $("priority-breakdown-list");
  if (!prioList) return;
  const rows = priorities.map((item) => {
    const li = el("li", "item-row");
    const main = el("div", "item-main");
    const pill = el("span", `priority-pill priority-${item.priority}`, item.priority);
    const title = el("p", "item-title");
    title.append(pill, document.createTextNode(`${item.open} open · ${item.done} done`));
    main.append(
      title,
      el("p", "item-meta", `${item.overdue} overdue · ${item.total} total`)
    );
    li.appendChild(main);
    return li;
  });
  prioList.replaceChildren(...rows);
}

function renderTagFocusInsights(tagFocus) {
  const tagList = $("tag-focus-list");
  if (!tagList) return;
  if (tagFocus.length === 0) {
    renderEmptyState(tagList, "No completed focus sessions in the last 30 days.");
    return;
  }
  const rows = tagFocus.slice(0, 6).map((item) =>
    createSummaryListItem(item.tag, `${item.minutes}m across ${item.sessions} sessions`)
  );
  tagList.replaceChildren(...rows);
}

function renderTagActivityInsights(tagActivity) {
  const activityList = $("tag-activity-list");
  if (!activityList) return;
  if (tagActivity.length === 0) {
    renderEmptyState(activityList, "No tagged items yet.");
    return;
  }
  const rows = tagActivity.slice(0, 6).map((item) => {
    const li = el("li", "item-row");
    const main = el("div", "item-main");
    main.append(
      el("p", "item-title", `${item.tag} (${item.total_items} items)`),
      el(
        "p",
        "item-meta",
        `${item.tasks_open} open · ${item.tasks_done} done · ${item.notes} notes · ${item.snippets} snippets · ${item.focus_minutes}m`
      )
    );
    const filterBtn = createActionButton(
      "Filter",
      "btn btn-secondary btn-sm",
      `Filter workspace by tag ${item.tag}`,
      () => {
        if ($("task-tag-filter")) $("task-tag-filter").value = item.tag;
        if ($("vault-tag-filter")) $("vault-tag-filter").value = item.tag;
        Promise.all([loadTasks(), loadVault()])
          .then(() => setFeedback(`Filtered tasks and vault by tag "${item.tag}".`))
          .catch((err) => setFeedback(err.message, true));
      }
    );
    const removeBtn = createActionButton(
      "Remove",
      "btn btn-danger btn-sm",
      `Remove tag ${item.tag}`,
      async () => {
        try {
          const res = await apiRequest("/api/tags/remove", {
            method: "POST",
            body: { tag: item.tag },
          });
          setFeedback(`Removed tag "${res.tag}" from ${res.updated.total} items.`);
          await refreshWorkspace();
        } catch (err) {
          setFeedback(err.message, true);
        }
      }
    );
    const tagActions = el("div", "button-row");
    tagActions.append(filterBtn, removeBtn);
    li.append(main, tagActions);
    return li;
  });
  activityList.replaceChildren(...rows);
}

function renderWeekdayInsights(weekdays) {
  const weekdayList = $("weekday-breakdown-list");
  if (!weekdayList) return;
  if (weekdays.length === 0) {
    renderEmptyState(weekdayList, "No weekday activity yet.");
    return;
  }
  const peakEvents = Math.max(1, ...weekdays.map((item) => Number(item.total_events || 0)));
  const rows = weekdays.map((item) =>
    createProgressListItem({
      title: `${item.weekday}: ${item.total_events} events`,
      meta: `${item.focus_minutes}m focus · ${item.tasks_completed} tasks · ${item.habit_checkins} habits`,
      value: item.total_events,
      max: peakEvents,
      ariaLabel: `${item.weekday} activity ${item.total_events} events`,
    })
  );
  weekdayList.replaceChildren(...rows);
}

function renderPeriodComparison(comparison) {
  const compList = $("period-comparison-list");
  if (!compList) return;
  const metrics = (comparison && comparison.metrics) || [];
  if (metrics.length === 0) {
    renderEmptyState(compList, "No comparison data available.");
    return;
  }
  const rows = metrics.map((item) => {
    const deltaSign = formatSignedDelta(item.delta);
    const pctStr =
      item.change_pct !== null && item.change_pct !== undefined
        ? `, ${formatSignedDelta(item.change_pct, "%")}`
        : "";
    return createSummaryListItem(
      `${item.label}: ${item.current}`,
      `prev ${item.previous} · ${deltaSign}${pctStr}`
    );
  });
  compList.replaceChildren(...rows);
}

function renderBacklogHealth(backlog) {
  const backlogList = $("backlog-health-list");
  if (!backlogList) return;
  if (!backlog) {
    renderEmptyState(backlogList, "No backlog data available.");
    return;
  }
  const avgLead = formatOptionalDays(backlog.avg_completion_days);
  const oldestTitle = backlog.oldest_open_task_id
    ? `#${backlog.oldest_open_task_id} ${backlog.oldest_open_task_title}`
    : "None";
  const oldestMeta = backlog.oldest_open_task_id
    ? `${backlog.oldest_open_days}d open`
    : "No open tasks";
  const entries = [
    {
      title: `Open / Done: ${backlog.open_tasks} / ${backlog.done_tasks}`,
      meta: `${backlog.completion_rate}% completion · ${backlog.total_tasks} total`,
    },
    {
      title: `Due Pressure: ${backlog.overdue_tasks} overdue · ${backlog.due_today_tasks} today`,
      meta: `${backlog.due_soon_tasks} due soon · ${backlog.no_due_tasks} no due date`,
    },
    {
      title: `Stale (>=${backlog.stale_days}d): ${backlog.stale_open_tasks} open`,
      meta: `Avg lead time: ${avgLead}`,
    },
    {
      title: `Oldest Open: ${oldestTitle}`,
      meta: oldestMeta,
    },
  ];
  const rows = entries.map((entry) =>
    createSummaryListItem(entry.title, entry.meta)
  );
  backlogList.replaceChildren(...rows);
}

function renderVelocityInsights(velocity) {
  const velocityList = $("velocity-report-list");
  if (!velocityList) return;
  const weeks = (velocity && velocity.weeks) || [];
  if (weeks.length === 0) {
    renderEmptyState(velocityList, "No velocity data available.");
    return;
  }
  const rows = [
    createSummaryListItem(
      `Weekly Avg: ${velocity.avg_tasks_per_week} tasks · ${velocity.avg_focus_minutes_per_week}m`,
      `${velocity.total_tasks_completed} tasks · ${velocity.total_focus_minutes}m over ${velocity.window_weeks}w`
    ),
    ...weeks.slice(-4).reverse().map((week) => {
      const lead = formatOptionalDays(week.avg_lead_days);
      return createSummaryListItem(
        `${week.week_start}..${week.week_end}: ${week.tasks_completed} tasks`,
        `${week.focus_minutes}m focus · ${week.habit_checkins} habits · lead ${lead}`
      );
    }),
  ];
  velocityList.replaceChildren(...rows);
}

function renderFocusDistribution(buckets) {
  const distList = $("focus-distribution-list");
  if (!distList) return;
  const items = buckets || [];
  if (items.length === 0 || items.every((item) => item.sessions === 0)) {
    renderEmptyState(distList, "No completed focus sessions in the last 30 days.");
    return;
  }
  const rows = items.map((item) =>
    createProgressListItem({
      title: `${item.label}: ${item.sessions} sessions`,
      meta: `${item.minutes}m (${item.minute_pct}% time · ${item.session_pct}% sessions)`,
      value: item.minute_pct,
      max: 100,
      ariaLabel: `${item.label} ${item.minute_pct}% focus time`,
    })
  );
  distList.replaceChildren(...rows);
}

function renderVaultStats(vault) {
  const vaultList = $("vault-stats-list");
  if (!vaultList) return;
  if (!vault) {
    renderEmptyState(vaultList, "No vault data available.");
    return;
  }
  const rows = [
    createSummaryListItem(
      `Items: ${vault.total_items} (${vault.total_notes} notes · ${vault.total_snippets} snippets)`,
      `${vault.notes_in_window} notes & ${vault.snippets_in_window} snippets added in ${vault.window_days}d`
    ),
    createSummaryListItem(
      `Metadata: ${vault.distinct_tags} tags · ${vault.distinct_languages} languages`,
      `Untagged: ${vault.untagged_notes} notes · ${vault.untagged_snippets} snippets`
    ),
    ...(vault.languages || []).slice(0, 4).map((item) =>
      createProgressListItem({
        title: `${item.language}: ${item.snippets} snippets`,
        meta: `${item.share_pct}% of snippets`,
        value: item.share_pct,
        max: 100,
        ariaLabel: `${item.language} ${item.share_pct}% of snippets`,
      })
    ),
  ];
  vaultList.replaceChildren(...rows);
}

function renderInsights(
  priorities,
  tagFocus,
  tagActivity = [],
  weekdays = [],
  comparison = null,
  backlog = null,
  velocity = null,
  focusDistribution = [],
  vaultStats = null
) {
  renderPriorityInsights(priorities);
  renderTagFocusInsights(tagFocus);
  renderTagActivityInsights(tagActivity);
  renderWeekdayInsights(weekdays);
  renderPeriodComparison(comparison);
  renderBacklogHealth(backlog);
  renderVelocityInsights(velocity);
  renderFocusDistribution(focusDistribution);
  renderVaultStats(vaultStats);
}

function renderWorkspaceSearchResults(data) {
  const container = $("workspace-search-results");
  const list = $("workspace-search-list");
  if (!container || !list) return;
  const entries = [];
  (data.tasks || []).forEach((t) => {
    entries.push({ kind: "Task", title: `#${t.id} ${t.title}`, meta: `${t.status} · ${t.priority}` });
  });
  (data.notes || []).forEach((n) => {
    entries.push({ kind: "Note", title: `#${n.id} ${n.title}`, meta: (n.tags || []).join(", ") || "note" });
  });
  (data.snippets || []).forEach((s) => {
    entries.push({ kind: "Snippet", title: `#${s.id} ${s.title}`, meta: s.language });
  });
  (data.habits || []).forEach((h) => {
    entries.push({ kind: "Habit", title: `#${h.id} ${h.name}`, meta: `${h.target_per_week}/week` });
  });

  container.hidden = false;
  if (entries.length === 0) {
    renderEmptyState(list, `No matches found for "${data.query}".`);
    return;
  }

  const rows = entries.slice(0, 12).map((entry) =>
    createSummaryListItem(`[${entry.kind}] ${entry.title}`, entry.meta)
  );
  list.replaceChildren(...rows);
}

async function refreshWorkspace() {
  const pill = $("server-status");
  const timerUrl = buildTimerQueryUrl();
  const habitsUrl = buildHabitQueryUrl();
  try {
    const [
      health,
      summary,
      timerData,
      focusOverview,
      habitsData,
      openTasksData,
      langsData,
      tagsData,
      prioData,
      tagFocusData,
      tagActivityData,
      activityHeatmapData,
      weekdaysData,
      compareData,
      backlogData,
      velocityData,
      focusDistData,
      vaultStatsData,
    ] = await Promise.all([
      apiRequest("/api/health"),
      apiRequest("/api/summary"),
      apiRequest(timerUrl),
      apiRequest("/api/stats/focus-overview?days=30"),
      apiRequest(habitsUrl),
      apiRequest("/api/tasks?status=todo"),
      apiRequest("/api/snippets/languages"),
      apiRequest("/api/tags"),
      apiRequest("/api/stats/priorities"),
      apiRequest("/api/stats/focus-by-tag?days=30"),
      apiRequest("/api/stats/tags?days=30"),
      apiRequest("/api/stats/activity?days=30"),
      apiRequest("/api/stats/weekdays?days=30"),
      apiRequest("/api/stats/compare?days=7"),
      apiRequest("/api/stats/backlog?stale_days=14"),
      apiRequest("/api/stats/velocity?weeks=6"),
      apiRequest("/api/stats/focus-distribution?days=30"),
      apiRequest("/api/stats/vault?days=30"),
    ]);
    populateSnippetLanguages(langsData.languages || []);
    populateTagFilters(tagsData.tags || []);
    await Promise.all([loadTasks(), loadTrends(), loadVault()]);
    renderSummary(summary);
    renderTimer(timerData);
    renderFocusOverview(focusOverview);
    renderHabits(habitsData.habits || []);
    populateTimerTasks(openTasksData.tasks || []);
    renderActivityHeatmap(activityHeatmapData);
    renderInsights(
      prioData.items || [],
      tagFocusData.items || [],
      tagActivityData.items || [],
      weekdaysData.items || [],
      compareData,
      backlogData,
      velocityData,
      focusDistData.items || [],
      vaultStatsData
    );
    pill.textContent = `Connected v${health.version}`;
    pill.className = "status-pill ok";
  } catch (err) {
    pill.textContent = "Disconnected";
    pill.className = "status-pill err";
    setFeedback(err.message, true);
  }
}

function showDialogModal(dialog) {
  if (!dialog) return;
  if (typeof dialog.showModal === "function") {
    dialog.showModal();
  } else {
    dialog.setAttribute("open", "");
  }
}

function closeDialogModal(dialog) {
  if (!dialog) return;
  if (typeof dialog.close === "function") {
    dialog.close();
  } else {
    dialog.removeAttribute("open");
  }
}

function openTaskEditDialog(task) {
  const dialog = $("task-edit-dialog");
  if (!dialog) return;
  $("edit-task-id").value = String(task.id);
  $("edit-task-title").value = task.title;
  $("edit-task-priority").value = task.priority;
  $("edit-task-due").value = task.due_date || "";
  $("edit-task-tags").value = (task.tags || []).join(", ");
  showDialogModal(dialog);
}

function openNoteEditDialog(note) {
  const dialog = $("note-edit-dialog");
  if (!dialog) return;
  $("edit-note-id").value = String(note.id);
  $("edit-note-title").value = note.title;
  $("edit-note-body").value = note.body || "";
  $("edit-note-tags").value = (note.tags || []).join(", ");
  showDialogModal(dialog);
}

function openSnippetEditDialog(snippet) {
  const dialog = $("snippet-edit-dialog");
  if (!dialog) return;
  $("edit-snippet-id").value = String(snippet.id);
  $("edit-snippet-title").value = snippet.title;
  $("edit-snippet-lang").value = snippet.language;
  $("edit-snippet-code").value = snippet.code;
  $("edit-snippet-tags").value = (snippet.tags || []).join(", ");
  showDialogModal(dialog);
}

function openHabitEditDialog(habit) {
  const dialog = $("habit-edit-dialog");
  if (!dialog) return;
  $("edit-habit-id").value = String(habit.id);
  $("edit-habit-name").value = habit.name;
  $("edit-habit-target").value = String(habit.target_per_week);
  showDialogModal(dialog);
}

function openSessionEditDialog(session) {
  const dialog = $("session-edit-dialog");
  if (!dialog) return;
  $("edit-session-id").value = String(session.id);
  $("edit-session-label").value = session.label;
  $("edit-session-minutes").value = String(session.duration_minutes);
  $("edit-session-task").value = session.task_id ? String(session.task_id) : "";
  showDialogModal(dialog);
}

async function renderHabitLogsList(habitId, habitName) {
  const list = $("habit-logs-list");
  if (!list) return;
  const data = await apiRequest(`/api/habits/${habitId}/logs?limit=20`);
  const logs = data.logs || [];
  if (logs.length === 0) {
    renderEmptyState(list, "No check-ins recorded yet.");
    return;
  }
  const rows = logs.map((entry) => {
    const li = el("li", "item-row");
    const main = el("div", "item-main");
    main.append(
      el("p", "item-title", entry.logged_date),
      el("p", "item-meta", `Logged ${entry.created_at}`)
    );
    const removeBtn = el("button", "btn btn-danger btn-sm", "Remove");
    removeBtn.type = "button";
    removeBtn.setAttribute("aria-label", `Remove check-in ${entry.logged_date}`);
    removeBtn.addEventListener("click", async () => {
      try {
        await apiRequest(`/api/habits/${habitId}/uncheck`, {
          method: "POST",
          body: { date: entry.logged_date },
        });
        setFeedback(`Removed check-in for "${habitName}" on ${entry.logged_date}.`);
        await renderHabitLogsList(habitId, habitName);
        await refreshWorkspace();
      } catch (err) {
        setFeedback(err.message, true);
      }
    });
    li.append(main, removeBtn);
    return li;
  });
  list.replaceChildren(...rows);
}

async function openHabitLogsDialog(habit) {
  const dialog = $("habit-logs-dialog");
  if (!dialog) return;
  $("habit-logs-habit-id").value = String(habit.id);
  $("habit-logs-title").textContent = `History: ${habit.name}`;
  $("habit-log-date").value = new Date().toISOString().slice(0, 10);
  await renderHabitLogsList(habit.id, habit.name);
  showDialogModal(dialog);
}

function wireEditDialog({ dialogId, formId, cancelId, idInputId, buildUrl, buildPayload, feedback }) {
  $(cancelId).addEventListener("click", () => {
    closeDialogModal($(dialogId));
  });
  $(formId).addEventListener("submit", async (event) => {
    event.preventDefault();
    const itemId = Number($(idInputId).value);
    const submitBtn = event.target.querySelector('button[type="submit"]');
    submitBtn.disabled = true;
    try {
      await apiRequest(buildUrl(itemId), {
        method: "PATCH",
        body: buildPayload(),
      });
      closeDialogModal($(dialogId));
      setFeedback(feedback);
      await refreshWorkspace();
    } catch (err) {
      setFeedback(err.message, true);
    } finally {
      submitBtn.disabled = false;
    }
  });
}

async function loadStandup(targetDate = "") {
  const query = targetDate ? `?date=${encodeURIComponent(targetDate)}` : "";
  const data = await apiRequest(`/api/standup${query}`);
  const preview = $("standup-markdown-preview");
  if (preview) {
    preview.textContent = data.markdown || "";
  }
  const dateInput = $("standup-date-input");
  if (dateInput && data.date) {
    dateInput.value = data.date;
  }
}

async function openStandupDialog() {
  const dialog = $("standup-dialog");
  if (!dialog) return;
  const dateInput = $("standup-date-input");
  const targetDate = (dateInput && dateInput.value) || "";
  await loadStandup(targetDate);
  showDialogModal(dialog);
}

function wireDialogLightDismissFallback() {
  if ("closedBy" in HTMLDialogElement.prototype) return;
  const outside = (event, dialog) => {
    const r = dialog.getBoundingClientRect();
    return (
      event.clientX < r.left ||
      event.clientX > r.right ||
      event.clientY < r.top ||
      event.clientY > r.bottom
    );
  };
  for (const dialog of document.querySelectorAll('dialog[closedby="any"]')) {
    let pressedOutside = false;
    dialog.addEventListener("pointerdown", (event) => {
      pressedOutside = outside(event, dialog);
    });
    dialog.addEventListener("pointerup", (event) => {
      if (pressedOutside && outside(event, dialog)) {
        dialog.close();
      }
    });
  }
}

function bindFilterReload(ids, loader, eventName = "change") {
  ids.forEach((id) => {
    $(id).addEventListener(eventName, () => {
      loader().catch((e) => setFeedback(e.message, true));
    });
  });
}

function wireEvents() {
  wireDialogLightDismissFallback();
  $("refresh-all-btn").addEventListener("click", () => {
    refreshWorkspace().then(() => setFeedback("Dashboard refreshed."));
  });

  $("standup-btn").addEventListener("click", () => {
    openStandupDialog().catch((err) => setFeedback(err.message, true));
  });

  $("standup-close-btn").addEventListener("click", () => {
    closeDialogModal($("standup-dialog"));
  });

  $("standup-date-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    try {
      await loadStandup($("standup-date-input").value);
      setFeedback("Standup digest updated.");
    } catch (err) {
      setFeedback(err.message, true);
    }
  });

  $("standup-copy-btn").addEventListener("click", () => {
    const text = $("standup-markdown-preview").textContent || "";
    copyTextToClipboard(
      text,
      "Copied standup Markdown.",
      "Unable to copy standup."
    );
  });

  $("workspace-search-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const query = $("workspace-search-input").value.trim();
    const entity = $("workspace-search-entity").value;
    if (!query) return;
    try {
      const results = await apiRequest(
        `/api/search?q=${encodeURIComponent(query)}&entity=${encodeURIComponent(entity)}`
      );
      renderWorkspaceSearchResults(results);
      setFeedback(`Search completed for "${query}".`);
    } catch (err) {
      setFeedback(err.message, true);
    }
  });

  $("workspace-search-clear-btn").addEventListener("click", () => {
    $("workspace-search-input").value = "";
    $("workspace-search-results").hidden = true;
    $("workspace-search-list").replaceChildren();
  });

  $("tag-rename-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    try {
      const result = await apiRequest("/api/tags/rename", {
        method: "POST",
        body: {
          old_tag: $("tag-rename-old").value,
          new_tag: $("tag-rename-new").value,
        },
      });
      event.target.reset();
      setFeedback(
        `Renamed tag "${result.old_tag}" to "${result.new_tag}" (${result.updated.total} updated).`
      );
      await refreshWorkspace();
    } catch (err) {
      setFeedback(err.message, true);
    }
  });

  wireEditDialog({
    dialogId: "task-edit-dialog",
    formId: "task-edit-form",
    cancelId: "task-edit-cancel-btn",
    idInputId: "edit-task-id",
    buildUrl: (id) => `/api/tasks/${id}`,
    buildPayload: () => ({
      title: $("edit-task-title").value,
      priority: $("edit-task-priority").value,
      tags: $("edit-task-tags").value,
      due_date: $("edit-task-due").value || null,
    }),
    feedback: "Task updated.",
  });

  wireEditDialog({
    dialogId: "note-edit-dialog",
    formId: "note-edit-form",
    cancelId: "note-edit-cancel-btn",
    idInputId: "edit-note-id",
    buildUrl: (id) => `/api/notes/${id}`,
    buildPayload: () => ({
      title: $("edit-note-title").value,
      body: $("edit-note-body").value,
      tags: $("edit-note-tags").value,
    }),
    feedback: "Note updated.",
  });

  wireEditDialog({
    dialogId: "snippet-edit-dialog",
    formId: "snippet-edit-form",
    cancelId: "snippet-edit-cancel-btn",
    idInputId: "edit-snippet-id",
    buildUrl: (id) => `/api/snippets/${id}`,
    buildPayload: () => ({
      title: $("edit-snippet-title").value,
      language: $("edit-snippet-lang").value,
      code: $("edit-snippet-code").value,
      tags: $("edit-snippet-tags").value,
    }),
    feedback: "Snippet updated.",
  });

  wireEditDialog({
    dialogId: "habit-edit-dialog",
    formId: "habit-edit-form",
    cancelId: "habit-edit-cancel-btn",
    idInputId: "edit-habit-id",
    buildUrl: (id) => `/api/habits/${id}`,
    buildPayload: () => ({
      name: $("edit-habit-name").value,
      target_per_week: Number($("edit-habit-target").value),
    }),
    feedback: "Habit updated.",
  });

  wireEditDialog({
    dialogId: "session-edit-dialog",
    formId: "session-edit-form",
    cancelId: "session-edit-cancel-btn",
    idInputId: "edit-session-id",
    buildUrl: (id) => `/api/timer/${id}`,
    buildPayload: () => {
      const rawTaskId = $("edit-session-task").value;
      return {
        label: $("edit-session-label").value,
        minutes: Number($("edit-session-minutes").value),
        task_id: rawTaskId ? Number(rawTaskId) : null,
      };
    },
    feedback: "Focus session updated.",
  });

  bindFilterReload(
    [
      "session-status-filter",
      "session-link-filter",
      "session-sort",
      "session-min-minutes",
      "session-max-minutes",
    ],
    loadTimer
  );
  bindFilterReload(["habit-status-filter", "habit-sort"], loadHabits);
  bindFilterReload(["habit-search"], loadHabits, "input");
  bindFilterReload(["session-search"], loadTimer, "input");

  $("check-all-habits-btn").addEventListener("click", async () => {
    try {
      const result = await apiRequest("/api/habits/check-all", { method: "POST", body: {} });
      const checked = result.checked ?? 0;
      setFeedback(
        checked === 0
          ? "No pending habits to check in today."
          : `Checked in ${checked} ${checked === 1 ? "habit" : "habits"} for ${result.date}.`
      );
      await refreshWorkspace();
    } catch (err) {
      setFeedback(err.message, true);
    }
  });

  $("uncheck-all-habits-btn").addEventListener("click", async () => {
    try {
      const result = await apiRequest("/api/habits/uncheck-all", { method: "POST", body: {} });
      const removed = result.removed ?? 0;
      setFeedback(
        removed === 0
          ? "No habit check-ins to remove today."
          : `Removed ${removed} habit ${removed === 1 ? "check-in" : "check-ins"} for ${result.date}.`
      );
      await refreshWorkspace();
    } catch (err) {
      setFeedback(err.message, true);
    }
  });

  $("clear-stopped-sessions-btn").addEventListener("click", async () => {
    try {
      const result = await apiRequest("/api/timer/clear-stopped", { method: "POST" });
      const deleted = result.deleted ?? 0;
      setFeedback(
        deleted === 0
          ? "No stopped focus sessions to clear."
          : `Cleared ${deleted} stopped ${deleted === 1 ? "session" : "sessions"}.`
      );
      await refreshWorkspace();
    } catch (err) {
      setFeedback(err.message, true);
    }
  });

  $("habit-logs-close-btn").addEventListener("click", () => {
    closeDialogModal($("habit-logs-dialog"));
  });

  $("habit-logs-date-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const habitId = Number($("habit-logs-habit-id").value);
    const habitTitle = $("habit-logs-title").textContent.replace(/^History:\s*/, "");
    const dateVal = $("habit-log-date").value;
    try {
      const res = await apiRequest(`/api/habits/${habitId}/check`, {
        method: "POST",
        body: { date: dateVal },
      });
      setFeedback(
        res.recorded
          ? `Checked in "${habitTitle}" for ${res.date}.`
          : `Already checked in for ${res.date}.`
      );
      await renderHabitLogsList(habitId, habitTitle);
      await refreshWorkspace();
    } catch (err) {
      setFeedback(err.message, true);
    }
  });

  $("task-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const titleInput = $("task-title");
    const submitBtn = event.target.querySelector('button[type="submit"]');
    submitBtn.disabled = true;
    try {
      await apiRequest("/api/tasks", {
        method: "POST",
        body: {
          title: titleInput.value,
          priority: $("task-priority").value,
          tags: $("task-tags").value,
          due_date: $("task-due").value || null,
        },
      });
      event.target.reset();
      setFeedback("Task added.");
      await refreshWorkspace();
    } catch (err) {
      setFeedback(err.message, true);
    } finally {
      submitBtn.disabled = false;
    }
  });

  $("clear-done-tasks-btn").addEventListener("click", async () => {
    try {
      const result = await apiRequest("/api/tasks/clear-done", { method: "POST" });
      const deleted = result.deleted ?? 0;
      setFeedback(
        deleted === 0
          ? "No completed tasks to clear."
          : `Cleared ${deleted} completed ${deleted === 1 ? "task" : "tasks"}.`
      );
      await refreshWorkspace();
    } catch (err) {
      setFeedback(err.message, true);
    }
  });

  bindFilterReload(
    [
      "task-status-filter",
      "task-priority-filter",
      "task-tag-filter",
      "task-sort",
      "task-since-filter",
      "task-until-filter",
    ],
    loadTasks
  );
  bindFilterReload(["task-search"], loadTasks, "input");
  bindFilterReload(["vault-search"], loadVault, "input");
  bindFilterReload(["snippet-lang-filter", "vault-tag-filter", "vault-sort"], loadVault);

  $("timer-start-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const rawTaskId = $("timer-task-select") ? $("timer-task-select").value : "";
    try {
      await apiRequest("/api/timer/start", {
        method: "POST",
        body: {
          label: $("timer-label-input").value,
          minutes: Number($("timer-minutes-input").value),
          task_id: rawTaskId ? Number(rawTaskId) : null,
        },
      });
      setFeedback("Focus timer started.");
      await refreshWorkspace();
    } catch (err) {
      setFeedback(err.message, true);
    }
  });

  $("timer-log-btn").addEventListener("click", async () => {
    const rawTaskId = $("timer-task-select") ? $("timer-task-select").value : "";
    const logDate = $("timer-log-date") ? $("timer-log-date").value : "";
    try {
      await apiRequest("/api/timer/log", {
        method: "POST",
        body: {
          label: $("timer-label-input").value,
          minutes: Number($("timer-minutes-input").value),
          task_id: rawTaskId ? Number(rawTaskId) : null,
          date: logDate || null,
        },
      });
      $("timer-label-input").value = "";
      if ($("timer-log-date")) $("timer-log-date").value = "";
      setFeedback("Focus session logged.");
      await refreshWorkspace();
    } catch (err) {
      setFeedback(err.message, true);
    }
  });

  $("timer-complete-btn").addEventListener("click", async () => {
    try {
      await apiRequest("/api/timer/stop", { method: "POST", body: { completed: true } });
      setFeedback("Focus session completed.");
      await refreshWorkspace();
    } catch (err) {
      setFeedback(err.message, true);
    }
  });

  $("timer-stop-btn").addEventListener("click", async () => {
    try {
      await apiRequest("/api/timer/stop", { method: "POST", body: { completed: false } });
      setFeedback("Focus session stopped.");
      await refreshWorkspace();
    } catch (err) {
      setFeedback(err.message, true);
    }
  });

  $("habit-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    try {
      await apiRequest("/api/habits", {
        method: "POST",
        body: {
          name: $("habit-name").value,
          target_per_week: Number($("habit-target").value),
        },
      });
      event.target.reset();
      $("habit-target").value = "7";
      setFeedback("Habit added.");
      await refreshWorkspace();
    } catch (err) {
      setFeedback(err.message, true);
    }
  });

  $("trend-metric").addEventListener("change", () => {
    if (state.trends) {
      renderTrendChart(state.trends);
    }
  });

  $("trend-days").addEventListener("change", () => {
    loadTrends().catch((e) => setFeedback(e.message, true));
  });

  $("note-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    try {
      await apiRequest("/api/notes", {
        method: "POST",
        body: {
          title: $("note-title").value,
          body: $("note-body").value,
          tags: $("note-tags").value,
        },
      });
      event.target.reset();
      setFeedback("Note saved.");
      await refreshWorkspace();
    } catch (err) {
      setFeedback(err.message, true);
    }
  });

  $("snippet-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    try {
      await apiRequest("/api/snippets", {
        method: "POST",
        body: {
          title: $("snippet-title").value,
          language: $("snippet-lang").value,
          code: $("snippet-code").value,
          tags: $("snippet-tags").value,
        },
      });
      event.target.reset();
      $("snippet-lang").value = "python";
      setFeedback("Snippet saved.");
      await refreshWorkspace();
    } catch (err) {
      setFeedback(err.message, true);
    }
  });

  [
    ["export-json-btn", "json"],
    ["export-csv-btn", "csv"],
    ["export-md-btn", "md"],
  ].forEach(([btnId, fmt]) => {
    $(btnId).addEventListener("click", () => {
      window.location.assign(`/api/export?format=${fmt}`);
    });
  });

  $("import-json-btn").addEventListener("click", () => {
    $("import-json-file").click();
  });

  $("import-json-file").addEventListener("change", async (event) => {
    const input = event.target;
    const file = input.files && input.files[0];
    if (!file) return;
    try {
      const raw = await file.text();
      const parsed = JSON.parse(raw);
      const res = await apiRequest("/api/import", {
        method: "POST",
        body: { snapshot: parsed },
      });
      setFeedback(
        `Imported ${res.total_imported} items (${res.tasks} tasks, ${res.sessions} sessions, ${res.notes} notes, ${res.snippets} snippets, ${res.habits} habits).`
      );
      await refreshWorkspace();
    } catch (err) {
      setFeedback(err.message || "Failed to import JSON backup.", true);
    } finally {
      input.value = "";
    }
  });
}

document.addEventListener("DOMContentLoaded", () => {
  wireEvents();
  refreshWorkspace();
});
