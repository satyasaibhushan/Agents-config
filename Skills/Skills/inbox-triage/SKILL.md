---
name: inbox-triage
description: Triage Task Finder, Jira, Work Gmail, and Slack into actions.
---

# Inbox triage

Triage pending backlogs (`background-task` executes one scoped item).

1. Read pending Task Finder items, assigned Jira tickets and relevant Slack mentions and threads. Use `jira-attachments` for evidence, `nook-browser` in Work for work email and `slack-operational-context` for ops alerts.
2. Group linked items by what needs attention now, what can be done next, what is waiting and what can be closed. Combine duplicates.
3. Confirm before bulk-dismissing noise unless authorized.
4. Only launch new T3 threads when asked. Route work to `sai-dev` (`vmockbox`) for VMock code, DevDock, UAT, staging, Jira; local Mac for Nook (Work Gmail, Cloud9, admin), personal repos, macOS tools. Include the ticket key, source links and permitted actions. Draft replies in chat unless asked to send them.
