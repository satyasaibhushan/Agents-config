---
name: slack-operational-context
description: Read VMock ops Slack channels and run authorized eks-uat-us windows.
---

# Slack operational context

Default scope is read-only over these channels (do not broaden into discussions/DMs unless scoped):
- `#code-builds` (`C033LNE918A`): read attachments/threads; match exact repo/service, revision, env.
- `#ops-manage-env` (`C03B0RDF3TN`): distinguish request/ack from ASG result (`Update Status ✅ Ok`); check later events.
- `#sso-error-mails` (`C04NA9J3NSY`): read attached email files, not just filenames.

Fetch fresh bounded by service/env/window; report unreadable gaps; verify at authoritative source. Never store message/email bodies in repo. Use `merge-train` for `#pr-raising` and `#cmc-deployments-team`.

Authorized `eks-uat-us` control (requires explicit user auth + end time/window, IST, max 24h, ~$10/hr):
- Target `eks-uat-us`, never legacy `uat-us` (ignore its recurring stop notices).
- Never send `/manage-env` via `slack_send_message` (posts plain text). Read `#ops-manage-env` via Slack MCP; execute `/manage-env` in Slack Web via Mac `nook-browser` (`Work` space) or ask user.
- Commands: `/manage-env start eks-uat-us until <time>`, `/manage-env uptime eks-uat-us from <start> to <end>` (up to seven days ahead). On timeout, check channel before resending.
- Early finish: check `/manage-env uptime eks-uat-us`. If you started it and are alone, use `/manage-env stop eks-uat-us`. Otherwise cancel only your booking with `/manage-env uptime eks-uat-us cancel`. Never stop a teammate's environment.
