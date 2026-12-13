---
name: new-relic-log-search
description: Discover services, search New Relic logs, and deduplicate errors.
---

# New Relic log search

Default `account_id`: `3393970`.

1. Discover first: `SELECT count(*) FROM Log WHERE service IS NOT NULL SINCE 30 minutes ago FACET service, app, entity.name, env LIMIT MAX`. Default prod: `env LIKE 'prod%'`.
2. Check every replica, task, host and revision. An empty queue or a quiet worker cannot prove completion.
3. Search literal, URL-encoded, fragment forms; corroborate full ID/account before trusting fragments or shared IPs. Query attributes, not just `message`.
4. Filter `level IN ('error','ERROR','Error')`. Extract exception, status, message, provider response; normalize volatile IDs/timestamps/offsets.
5. Share exact NRQL + message ID. Use Copilot/ECS for CMC production shell access.
