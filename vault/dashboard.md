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
> **Tier:** Silver | **Version:** 1.1.0 | **Watchers:** Clipboard, File, Email, Calendar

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

## Blocked / Failed Decisions

> [!danger] These decisions failed during MCP execution. Check logs for details.

```dataview
TABLE WITHOUT ID
  id AS "Decision",
  action_type AS "Action",
  related_task AS "Task",
  dateformat(date(created), "MMM dd, HH:mm") AS "Created"
FROM "decisions"
WHERE status = "blocked" OR status = "rejected"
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
*Jarvis v1.1.0-silver | Watchers: clipboard, file, email, calendar | Dashboard auto-refreshes via Dataview*
