---
id: "dashboard"
type: memory
status: completed
created: 2026-02-12T00:00:00
source: human
safety_level: auto
tags: [dashboard, home]
---

# Jarvis — AI Employee Dashboard

> [!info] System Status
> **Tier:** Platinum | **Version:** 1.3.0 | **Watchers:** Clipboard, File, Email, Calendar | **Memory:** Active + SQLite | **Agents:** Planner, Executor, Reviewer

---

## Awaiting Your Approval

> [!warning] These decisions need your review. Create an approval file to proceed.

```dataview
TABLE WITHOUT ID
  id AS "Decision",
  action_type AS "Action",
  safety_level AS "Safety",
  related_task AS "Task",
  dateformat(date(created), "MMM dd, HH:mm") AS "Created"
FROM "decisions"
WHERE status = "pending"
SORT created DESC
```

> [!tip] How to approve
> Create `vault/approved/APPROVED-{id}.md` with `approved: true` to authorize execution.

---

## Approved — Ready to Execute

> [!success] These decisions are approved and will execute on the next orchestrator cycle.

```dataview
TABLE WITHOUT ID
  id AS "Decision",
  action_type AS "Action",
  related_task AS "Task",
  dateformat(date(created), "MMM dd, HH:mm") AS "Proposed"
FROM "decisions"
WHERE status = "pending"
  AND id = any(map(file.lists, (x) => x.text), (t) => t)
SORT created DESC
```

```dataview
TABLE WITHOUT ID
  file.name AS "Approval",
  dateformat(date(created), "MMM dd, HH:mm") AS "Approved At"
FROM "approved"
SORT created DESC
LIMIT 5
```

---

## Blocked — MCP Failures

> [!danger] These decisions failed during MCP execution. Check logs for details.

```dataview
TABLE WITHOUT ID
  id AS "Decision",
  action_type AS "Action",
  related_task AS "Task",
  dateformat(date(created), "MMM dd, HH:mm") AS "Created"
FROM "decisions"
WHERE status = "blocked"
SORT created DESC
```

## Rejected — Duplicates

> [!caution] These decisions were auto-rejected because an identical completed action already exists.

```dataview
TABLE WITHOUT ID
  id AS "Decision",
  action_type AS "Action",
  related_task AS "Task",
  dateformat(date(created), "MMM dd, HH:mm") AS "Created"
FROM "decisions"
WHERE status = "rejected"
SORT created DESC
```

---

## Completed Actions

### By Type

> [!note] All successfully executed decisions, grouped by action type.

```dataview
TABLE WITHOUT ID
  id AS "Decision",
  action_type AS "Type",
  safety_level AS "Safety",
  related_task AS "Task",
  dateformat(date(created), "MMM dd, HH:mm") AS "Completed"
FROM "decisions"
WHERE status = "completed" AND action_type = "send_email"
SORT created DESC
LIMIT 10
```

```dataview
TABLE WITHOUT ID
  id AS "Decision",
  action_type AS "Type",
  related_task AS "Task",
  dateformat(date(created), "MMM dd, HH:mm") AS "Completed"
FROM "decisions"
WHERE status = "completed" AND action_type = "create_calendar_event"
SORT created DESC
LIMIT 10
```

```dataview
TABLE WITHOUT ID
  id AS "Decision",
  action_type AS "Type",
  related_task AS "Task",
  dateformat(date(created), "MMM dd, HH:mm") AS "Completed"
FROM "decisions"
WHERE status = "completed"
  AND action_type != "send_email"
  AND action_type != "create_calendar_event"
SORT created DESC
LIMIT 10
```

### Summary Counts

```dataview
TABLE WITHOUT ID
  action_type AS "Action Type",
  length(rows) AS "Count"
FROM "decisions"
WHERE status = "completed"
GROUP BY action_type
SORT length(rows) DESC
```

---

## Active Tasks

> [!todo] Work items currently being tracked by the orchestrator.

```dataview
TABLE WITHOUT ID
  id AS "Task",
  choice(status = "in_progress", "🔄 In Progress",
    choice(status = "pending", "⏳ Pending",
      choice(status = "blocked", "🚫 Blocked", status)
    )
  ) AS "Status",
  source AS "Source",
  source_event AS "From Event",
  dateformat(date(created), "MMM dd, HH:mm") AS "Created"
FROM "tasks"
WHERE status != "completed" AND status != "rejected"
SORT choice(status = "in_progress", 0, choice(status = "blocked", 1, 2)) ASC, created DESC
```

### Completed Tasks

```dataview
TABLE WITHOUT ID
  id AS "Task",
  source_event AS "From Event",
  dateformat(date(created), "MMM dd, HH:mm") AS "Created"
FROM "tasks"
WHERE status = "completed"
SORT created DESC
LIMIT 10
```

---

## Inbox — Recent Events

> [!abstract] Raw events from watchers (clipboard, file, email, calendar).

```dataview
TABLE WITHOUT ID
  id AS "Event",
  source AS "Watcher",
  choice(status = "pending", "🟡 New", "✅ Processed") AS "Status",
  dateformat(date(created), "MMM dd, HH:mm") AS "Received"
FROM "inbox"
SORT created DESC
LIMIT 15
```

### Inbox by Source

```dataview
TABLE WITHOUT ID
  source AS "Watcher",
  length(rows) AS "Events"
FROM "inbox"
GROUP BY source
SORT length(rows) DESC
```

---

## Error Log

> [!danger] Recent errors and MCP failures from orchestrator logs.

![[{{date:YYYY-MM-DD}}_log]]

### Recent Log Files

```dataview
TABLE WITHOUT ID
  file.name AS "Log",
  dateformat(date(created), "MMM dd") AS "Date"
FROM "logs"
SORT created DESC
LIMIT 7
```

---

## Memory & Learning

> [!brain] Learned knowledge persisted across orchestrator cycles. Duplicate entries are automatically rejected.

### Contacts

```dataview
TABLE WITHOUT ID
  regexreplace(L.text, ".*\] ", "") AS "Entry",
  regexreplace(regexreplace(L.text, ".*\(source: ", ""), "\).*", "") AS "Source"
FROM "memory/contacts"
FLATTEN file.lists AS L
WHERE L.text AND contains(L.text, "[")
LIMIT 10
```

### Preferences

```dataview
TABLE WITHOUT ID
  regexreplace(L.text, ".*\] ", "") AS "Entry",
  regexreplace(regexreplace(L.text, ".*\(source: ", ""), "\).*", "") AS "Source"
FROM "memory/preferences"
FLATTEN file.lists AS L
WHERE L.text AND contains(L.text, "[")
LIMIT 10
```

### Facts

```dataview
TABLE WITHOUT ID
  regexreplace(L.text, ".*\] ", "") AS "Entry",
  regexreplace(regexreplace(L.text, ".*\(source: ", ""), "\).*", "") AS "Source"
FROM "memory/facts"
FLATTEN file.lists AS L
WHERE L.text AND contains(L.text, "[")
LIMIT 10
```

### Memory Statistics

| Category | Entries |
|---|---|
| Contacts | `dataviewjs dv.span(dv.page("memory/contacts")?.file?.lists?.length ?? 0)` |
| Preferences | `dataviewjs dv.span(dv.page("memory/preferences")?.file?.lists?.length ?? 0)` |
| Facts | `dataviewjs dv.span(dv.page("memory/facts")?.file?.lists?.length ?? 0)` |
| **Total** | `dataviewjs dv.span((dv.page("memory/contacts")?.file?.lists?.length ?? 0) + (dv.page("memory/preferences")?.file?.lists?.length ?? 0) + (dv.page("memory/facts")?.file?.lists?.length ?? 0))` |

### Decision Execution Stats

```dataviewjs
let completed = dv.pages('"decisions"').where(p => p.status == "completed").length;
let blocked = dv.pages('"decisions"').where(p => p.status == "blocked").length;
let rejected = dv.pages('"decisions"').where(p => p.status == "rejected").length;
let total = completed + blocked + rejected;
let pct = total > 0 ? Math.round(completed / total * 100) : 0;
let barFull = Math.round(pct / 5);
let barEmpty = 20 - barFull;
let bar = "█".repeat(barFull) + "░".repeat(barEmpty);
dv.paragraph(`**Success Rate:** ${bar} **${pct}%** (${completed} completed / ${total} resolved)`);
dv.paragraph(`✅ Completed: **${completed}** | ❌ Blocked: **${blocked}** | 🔁 Duplicate Rejected: **${rejected}**`);
```

---

## Insights

> [!hint] Auto-generated intelligence from memory + decision history analysis.

### Pending Emails by Contact

> Pending email decisions matched to known contacts. Unknown recipients should be saved to memory.

```dataview
TABLE WITHOUT ID
  id AS "Decision",
  related_task AS "Task",
  dateformat(date(created), "MMM dd, HH:mm") AS "Created"
FROM "decisions"
WHERE status = "pending" AND action_type = "send_email"
SORT created DESC
```

### Failure Hotspots

```dataviewjs
let blocked = dv.pages('"decisions"').where(p => p.status == "blocked");
let byType = {};
for (let p of blocked) {
  let t = p.action_type || "unknown";
  byType[t] = (byType[t] || 0) + 1;
}
let rows = Object.entries(byType).filter(([,c]) => c >= 2).sort((a,b) => b[1] - a[1]);
if (rows.length > 0) {
  dv.table(["Action Type", "Failures", "Status"],
    rows.map(([t, c]) => [t, c, c >= 3 ? "🔴 Critical" : "🟡 Warning"])
  );
} else {
  dv.paragraph("✅ No repeated failures detected.");
}
```

### Preference Conflicts

> [!caution] Review preferences that may contradict each other. The orchestrator uses the most recent entry, but conflicts should be resolved manually.

```dataviewjs
let prefs = dv.page("memory/preferences");
if (prefs && prefs.file && prefs.file.lists) {
  let lines = prefs.file.lists.map(l => l.text);
  let opposing = [
    [["concise","brief","short"], ["detailed","verbose","long"]],
    [["formal"], ["casual","informal"]],
    [["always"], ["never"]]
  ];
  let conflicts = [];
  for (let i = 0; i < lines.length; i++) {
    for (let j = i+1; j < lines.length; j++) {
      let a = lines[i].toLowerCase(), b = lines[j].toLowerCase();
      for (let [gx, gy] of opposing) {
        if ((gx.some(k => a.includes(k)) && gy.some(k => b.includes(k))) ||
            (gy.some(k => a.includes(k)) && gx.some(k => b.includes(k)))) {
          conflicts.push([lines[i], lines[j]]);
          break;
        }
      }
    }
  }
  if (conflicts.length > 0) {
    dv.table(["Older Entry", "Newer Entry"], conflicts);
  } else {
    dv.paragraph("✅ No conflicting preferences found.");
  }
} else {
  dv.paragraph("No preferences recorded yet.");
}
```

---

## System Overview

### Decision Pipeline

| Stage | Query |
|---|---|
| Pending approval | `dataviewjs dv.span(dv.pages('"decisions"').where(p => p.status == "pending").length)` |
| Approved (queued) | `dataviewjs dv.span(dv.pages('"approved"').length)` |
| Blocked / Failed | `dataviewjs dv.span(dv.pages('"decisions"').where(p => p.status == "blocked" || p.status == "rejected").length)` |
| Completed | `dataviewjs dv.span(dv.pages('"decisions"').where(p => p.status == "completed").length)` |

### Task Pipeline

| Stage | Query |
|---|---|
| Pending | `dataviewjs dv.span(dv.pages('"tasks"').where(p => p.status == "pending").length)` |
| In Progress | `dataviewjs dv.span(dv.pages('"tasks"').where(p => p.status == "in_progress").length)` |
| Blocked | `dataviewjs dv.span(dv.pages('"tasks"').where(p => p.status == "blocked").length)` |
| Completed | `dataviewjs dv.span(dv.pages('"tasks"').where(p => p.status == "completed").length)` |

---

## Quick Actions

- **Approve a decision:** Create `vault/approved/APPROVED-DEC-{NNN}.md` with `approved: true`
- **Create a manual task:** Add a `.md` file in `vault/tasks/` with proper frontmatter
- **Check safety rules:** Open `config/safety_rules.yaml`
- **View constitution:** Open `CONSTITUTION.md`

---

## Agent Status (Platinum)

> [!info] Multi-agent pipeline: Planner → Executor → Reviewer runs each cycle.

| Agent | Role | Status |
|---|---|---|
| Planner | Inbox → Tasks + Decisions | Auto (rule-based) |
| Executor | Approved decisions → MCP | Auto + Gated |
| Reviewer | Validate completed, flag errors | Auto |

---

## Health Monitor

> [!abstract] Cycle metrics stored in `vault/.analytics.db` (SQLite, analytics-only).

- **Check health:** Run `python orchestrator/main.py --demo` for a live status report.
- **DB tables:** `cycle_metrics`, `agent_runs`
- **Thresholds:** Error rate ≥ 20% → degraded; ≥ 50% → critical. Blocked decisions ≥ 5 → degraded; ≥ 10 → critical.

---

## Scheduler

> [!tip] Add `schedule: daily` (or `hourly`, `weekly`, `cron:HH:MM`) to any task frontmatter to enable recurring triggers.

```dataview
TABLE WITHOUT ID
  id AS "Task",
  schedule AS "Schedule",
  status AS "Status",
  dateformat(date(created), "MMM dd, HH:mm") AS "Created"
FROM "tasks"
WHERE schedule
SORT created DESC
```

---

## Cycle Metrics (SQLite)

> [!note] Metrics are written to `vault/.analytics.db` after every MultiAgent cycle.
> Use a SQLite browser or `sqlite3 vault/.analytics.db "SELECT * FROM cycle_metrics ORDER BY id DESC LIMIT 10;"` to inspect.

| Metric | Description |
|---|---|
| `cycle_metrics` | elapsed_seconds, decisions_executed, decisions_blocked, status |
| `agent_runs` | agent_name, elapsed_seconds, tasks_processed, status |

---

*Jarvis v1.3.0-platinum | Multi-agent pipeline | SQLite analytics | Scheduler | Watchers: clipboard, file, email, calendar | Dashboard auto-refreshes via Dataview*
