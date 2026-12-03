---
name: inbox-triage
description: Triage pending work across Task Finder, Jira, Work Gmail, and Slack into actionable buckets, dismiss noise, and launch targeted T3 investigation threads to drive pending items to zero.
---

# Inbox Triage

Use this skill when organizing, prioritizing, or clearing pending work across
Task Finder, Jira, Work Gmail, and Slack. For executing a single already-scoped
Task Finder item, use `background-task`.

## 1. Gather current pending items

Read fresh state across the relevant sources without mutating anything yet:

- **Task Finder:** pending tasks and inbox items.
- **Jira:** open tickets assigned to Sai or actively waiting on him (use
  `jira-attachments` when screenshots or files carry the context).
- **Work Gmail:** check via `nook-browser` (`Work` space); remember `gmail`
  MCP is personal Gmail only.
- **Slack:** relevant DMs, mentions, and `#cmc-deployments-team` /
  operational channels (`slack-operational-context`).

## 2. Bucket and deduplicate

Organize every item into four clear buckets with clickable links:

1. **Urgent / Blocking:** production or staging breakage, active QA blockers,
   or direct asks from leads.
2. **Actionable:** bounded fixes, PR merges (`merge-train`), Cloud9 env
   updates (`cloud9-copilot-ops`), or questions needing an answer.
3. **Waiting / In-flight:** already owned by an open PR, running T3 thread, or
   blocked on someone else's reply.
4. **Closeable / Noise:** duplicate child tickets covered by a parent tracker,
   resolved alerts, or stale notifications ready to dismiss.

## 3. Dispatch cleanly

- Call out obvious noise/child tickets that can be dismissed in bulk, and
  confirm before dismissing unless already authorized.
- When launching investigations for real items, start focused top-level T3
  threads on the right machine:
  - **`sai-dev` (`vmockbox`):** VMock backend/frontend code, DevDock, UAT,
    staging, and Jira bug fixes.
  - **Local Mac:** Nook browser tasks (Work Gmail, Cloud9, UAT admin), personal
    projects, and macOS tools.
- Seed each launched thread with the exact ticket key, PR links, Slack people
  or threads to check, and explicit write boundaries.
- Draft Jira comments, Slack replies, and emails in chat for the user to post;
  never post externally without explicit authorization.
