---
name: sync-agent-config
description: Roll out merged Agents-config changes to the requested machines and accounts.
---

# Sync agent config

Only roll out when asked. Verify the merge on `origin/main` and identify the target hosts and accounts.

1. In each `~/Agents/Config`, check for clean `main` and the expected remote. Fetch and inspect incoming commits. Stop on local commits, divergence or a dirty checkout. Run `git pull --ff-only origin main` once per checkout. Both devbox accounts share `/srv/Agents/Config`.
2. Per account, check `agents-config plan` and the selected profile. Run `agents-config apply --sync` within the authorized scope. Leave skipped live edits alone.
3. Recheck the plan, rendered files and revision. Report drift and unreachable targets separately.
