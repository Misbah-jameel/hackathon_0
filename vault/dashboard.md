---
id: "dashboard"
type: memory
status: completed
created: 2026-02-12T00:00:00
source: human
safety_level: auto
tags: [dashboard, home]
---

# AI Employee Dashboard

## Pending Decisions
```dataview
TABLE status, action_type, created
FROM "decisions"
WHERE status = "pending"
SORT created DESC
```

## Active Tasks
```dataview
TABLE status, source, tags
FROM "tasks"
WHERE status != "completed" AND status != "rejected"
SORT created DESC
```

## Recent Inbox Events
```dataview
TABLE source, status, created
FROM "inbox"
SORT created DESC
LIMIT 10
```

## Today's Log
![[{{date:YYYY-MM-DD}}_log]]

---
*System: Jarvis v1.0.0-bronze | Tier: Bronze*
