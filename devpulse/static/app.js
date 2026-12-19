"use strict";

const state = {
  activeTimer: null,
  timerIntervalId: null,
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

function setFeedback(message, isError = false) {
  const box = $("live-feedback");
  if (!box) return;
  box.textContent = message;
  box.style.color = isError ? "var(--danger)" : "var(--brand)";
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

  $("kpi-tasks-open").textContent = String(counts.tasks_open ?? 0);
  $("kpi-tasks-done").textContent = `${counts.tasks_done ?? 0} completed`;
  $("kpi-focus-today").textContent = `${daily.focus_minutes ?? 0}m`;
  $("kpi-focus-week").textContent = `${weekly.focus_minutes ?? 0}m this week`;
  $("kpi-top-streak").textContent = `${summary.top_streak ?? 0}d`;
  $("kpi-habits-count").textContent = `${counts.habits ?? 0} tracked habits`;
  const vaultTotal = (counts.notes ?? 0) + (counts.snippets ?? 0);
  $("kpi-vault-total").textContent = String(vaultTotal);
  $("kpi-vault-detail").textContent = `${counts.notes ?? 0} notes, ${counts.snippets ?? 0} snippets`;
}

function renderTasks(tasks) {
  const list = $("task-list");
  $("task-count-badge").textContent = String(tasks.length);
  if (tasks.length === 0) {
    const empty = el("li", "item-row");
    empty.appendChild(el("p", "muted", "No tasks match the current filter."));
    list.replaceChildren(empty);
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
    if (task.status !== "done") {
      const doneBtn = el("button", "btn btn-secondary btn-sm", "Complete");
      doneBtn.type = "button";
      doneBtn.setAttribute("aria-label", `Complete task ${task.title}`);
      doneBtn.addEventListener("click", async () => {
        try {
          await apiRequest(`/api/tasks/${task.id}/done`, { method: "POST" });
          setFeedback(`Completed task "${task.title}".`);
          await refreshWorkspace();
        } catch (err) {
          setFeedback(err.message, true);
        }
      });
      actions.appendChild(doneBtn);
    }

    const delBtn = el("button", "btn btn-danger btn-sm", "Delete");
    delBtn.type = "button";
    delBtn.setAttribute("aria-label", `Delete task ${task.title}`);
    delBtn.addEventListener("click", async () => {
      try {
        await apiRequest(`/api/tasks/${task.id}`, { method: "DELETE" });
        setFeedback(`Deleted task "${task.title}".`);
        await refreshWorkspace();
      } catch (err) {
        setFeedback(err.message, true);
      }
    });
    actions.appendChild(delBtn);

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
    $("active-timer-label").textContent = active.label;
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
    const empty = el("li", "item-row");
    empty.appendChild(el("p", "muted", "No focus sessions logged yet."));
    sessionList.replaceChildren(empty);
    return;
  }

  const items = sessions.slice(0, 6).map((session) => {
    const li = el("li", "item-row");
    const main = el("div", "item-main");
    main.append(
      el("p", "item-title", session.label),
      el("p", "item-meta", `${session.duration_minutes}m · ${session.status}`)
    );
    li.appendChild(main);
    return li;
  });
  sessionList.replaceChildren(...items);
}

function renderHabits(habits) {
  const list = $("habit-list");
  $("habit-count-badge").textContent = String(habits.length);
  if (habits.length === 0) {
    const empty = el("li", "item-row");
    empty.appendChild(el("p", "muted", "No habits tracked yet."));
    list.replaceChildren(empty);
    return;
  }

  const items = habits.map((habit) => {
    const li = el("li", "item-row");
    const main = el("div", "item-main");
    const streakLabel = `${habit.current_streak}d streak (best ${habit.longest_streak}d · ${habit.total_checkins} total)`;
    main.append(
      el("p", "item-title", habit.name),
      el("p", "item-meta", `${streakLabel} · target ${habit.target_per_week}/wk`)
    );

    const actions = el("div", "button-row");
    const checkBtn = el(
      "button",
      `btn btn-sm ${habit.checked_today ? "btn-secondary" : "btn-primary"}`,
      habit.checked_today ? "Checked Today" : "Check In"
    );
    checkBtn.type = "button";
    checkBtn.disabled = Boolean(habit.checked_today);
    checkBtn.setAttribute("aria-label", `Check in habit ${habit.name}`);
    checkBtn.addEventListener("click", async () => {
      try {
        await apiRequest(`/api/habits/${habit.id}/check`, { method: "POST", body: {} });
        setFeedback(`Checked in "${habit.name}".`);
        await refreshWorkspace();
      } catch (err) {
        setFeedback(err.message, true);
      }
    });

    const delBtn = el("button", "btn btn-danger btn-sm", "Remove");
    delBtn.type = "button";
    delBtn.setAttribute("aria-label", `Delete habit ${habit.name}`);
    delBtn.addEventListener("click", async () => {
      try {
        await apiRequest(`/api/habits/${habit.id}`, { method: "DELETE" });
        setFeedback(`Removed habit "${habit.name}".`);
        await refreshWorkspace();
      } catch (err) {
        setFeedback(err.message, true);
      }
    });

    actions.append(checkBtn, delBtn);
    li.append(main, actions);
    return li;
  });
  list.replaceChildren(...items);
}

async function loadTasks() {
  const params = new URLSearchParams();
  const status = $("task-status-filter").value;
  const search = $("task-search").value.trim();
  const sort = $("task-sort").value;
  if (status) params.set("status", status);
  if (search) params.set("search", search);
  if (sort) params.set("sort", sort);
  const query = params.toString();
  const data = await apiRequest(`/api/tasks${query ? `?${query}` : ""}`);
  renderTasks(data.tasks || []);
}

async function refreshWorkspace() {
  const pill = $("server-status");
  try {
    const [health, summary, timerData, habitsData] = await Promise.all([
      apiRequest("/api/health"),
      apiRequest("/api/summary"),
      apiRequest("/api/timer?limit=6"),
      apiRequest("/api/habits"),
    ]);
    await loadTasks();
    renderSummary(summary);
    renderTimer(timerData);
    renderHabits(habitsData.habits || []);
    pill.textContent = `Connected v${health.version}`;
    pill.className = "status-pill ok";
  } catch (err) {
    pill.textContent = "Disconnected";
    pill.className = "status-pill err";
    setFeedback(err.message, true);
  }
}

function wireEvents() {
  $("refresh-all-btn").addEventListener("click", () => {
    refreshWorkspace().then(() => setFeedback("Dashboard refreshed."));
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

  ["task-status-filter", "task-sort"].forEach((id) => {
    $(id).addEventListener("change", () => loadTasks().catch((e) => setFeedback(e.message, true)));
  });
  $("task-search").addEventListener("input", () => {
    loadTasks().catch((e) => setFeedback(e.message, true));
  });

  $("timer-start-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    try {
      await apiRequest("/api/timer/start", {
        method: "POST",
        body: {
          label: $("timer-label-input").value,
          minutes: Number($("timer-minutes-input").value),
        },
      });
      setFeedback("Focus timer started.");
      await refreshWorkspace();
    } catch (err) {
      setFeedback(err.message, true);
    }
  });

  $("timer-log-btn").addEventListener("click", async () => {
    try {
      await apiRequest("/api/timer/log", {
        method: "POST",
        body: {
          label: $("timer-label-input").value,
          minutes: Number($("timer-minutes-input").value),
        },
      });
      $("timer-label-input").value = "";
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
}

document.addEventListener("DOMContentLoaded", () => {
  wireEvents();
  refreshWorkspace();
});
