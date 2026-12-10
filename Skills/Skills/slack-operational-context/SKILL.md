---
name: slack-operational-context
description: Read VMock automated Slack notifications for build and deployment failures, environment availability, and SSO or CSV-upload errors, and follow #ops-manage-env start/stop etiquette when explicitly authorized to manage off-hours UAT windows.
---

## Slack operational context

For routine operational context, use only these automated notification
channels. Other channels require an explicit task scope; do not expand the
search into discussion channels or DMs by default.

- `#code-builds` (`C033LNE918A`): build and deployment notifications.
  Read message attachments and relevant thread replies; plain message text
  can be empty even when an attachment contains a failure. Match the exact
  repository or service, revision, and environment before attributing a
  notification to a change.
- `#ops-manage-env` (`C03B0RDF3TN`): environment start/stop results,
  scheduled operations, and skipped stops with grace periods. Distinguish
  a request or acknowledgement from its result, and check later events
  before explaining an environment's availability.
- `#sso-error-mails` (`C04NA9J3NSY`): automated error emails, including
  CSV-upload errors. Read the attached email file when needed; a filename
  alone does not establish the cause, affected client, or resolution.

Fetch relevant notifications fresh through authenticated read tools, bounded
by the task's service, environment, and time window. Follow relevant threads
and attachments without broadening the channel scope. If content cannot be
read, report that gap rather than infer it. Slack is supporting evidence;
verify deployment, runtime, or ticket state at its authoritative source
before claiming success or recovery.

## Starting and stopping `eks-uat-us` in `#ops-manage-env`

Default authority is **read-only**. Only start or stop `eks-uat-us` when the
user has explicitly authorized off-hours environment control **and** stated an
end time or window. Never start or extend past the authorized time.

- **Slash command, not a plain message:** `/manage-env` is a Slack slash
  command, not a bot mention. Calling Slack MCP `slack_send_message`
  (`chat.postMessage`) with `/manage-env ...` only posts plain text and does
  not trigger opsbot; never send `/manage-env` through `slack_send_message`.
  Use Slack MCP reads (delegated to a Slack-enabled agent if this session
  lacks Slack tools) to inspect `#ops-manage-env` (`C03B0RDF3TN`) for active
  bookings, acknowledgements (`Request to start ... acknowledged successfully`),
  and results (`Eks-Uat-Us Environment: Start operation requested` with per-ASG
  `Update Status ✅ Ok`). To actually invoke `/manage-env` when explicitly
  authorized, run it in Slack Web through the linked work laptop's Nook browser
  (`nook-browser`, `logins: "Work"` -> `#ops-manage-env`), or ask the user to
  run it if Slack Web is not signed in there.
- **Target `eks-uat-us`, never `uat-us`:** `uat-us` is legacy ECS and incurs
  cost if started by mistake (stop it immediately if accidentally started, and
  ignore the recurring 3-hour `Uat-Us ... Stop operation requested` noise).
- **Book only the time needed (~$10/hour while up):** All times are IST
  (formats like `23:30`, `11:30pm`, `tomorrow 6am`, `sat 10:00`; max 24 hours,
  up to 7 days ahead). Book slightly early if pods need warmup before a demo.
  - `/manage-env start eks-uat-us until <time>` starts now, skips scheduled
    stops until `<time>`, and stops automatically when the window ends.
  - `/manage-env uptime eks-uat-us from <start> to <end>` books a future window.
  - `/manage-env uptime eks-uat-us` lists active bookings.
  - `/manage-env uptime eks-uat-us cancel` cancels only your own bookings.
  - `/manage-env stop eks-uat-us` stops immediately and ends any running window.
- **Timeouts:** If Slack reports a slash-command timeout, read
  `#ops-manage-env` before resending because the command usually went through.
- **Clean up when done:** If you started `eks-uat-us` and finish before the
  booked end time, check active bookings first (`/manage-env uptime eks-uat-us`
  or recent `#ops-manage-env` messages). If no one else holds an active
  booking, run `/manage-env stop eks-uat-us`. If another teammate also booked a
  window, run `/manage-env uptime eks-uat-us cancel` so you cancel only your
  own booking without stopping theirs. Never stop an environment someone else
  started.

Keep stable channel routing and read rules in this skill. For PR raising (`#pr-raising`) and deployment merge threads (`#cmc-deployments-team`), use `merge-train`. Keep task findings in the
task's chat with source links and timestamps. Do not retain message histories,
email bodies, credentials, or personal data in this repository. Apart from the
explicitly authorized `#ops-manage-env` flow above, these rules authorize reads
only, not posting, reactions, commands, environment changes, or scheduling
automation.
