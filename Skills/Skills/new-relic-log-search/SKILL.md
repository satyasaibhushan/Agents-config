---
name: new-relic-log-search
description: Search New Relic logs, discover matching services, count errors, and compile deduplicated production errors. Use when the user asks about New Relic logs, log counts, errors, production logs, or service/project-specific failures.
---

# New Relic Log Search

Use New Relic `account_id` `3393970` by default.

## 1. Discover services and environments first

Never assume the service or env name. Discover matching `service`, `app`, or
`entity.name` values first, and include all matching variants:

```sql
SELECT count(*)
FROM Log
WHERE service IS NOT NULL
SINCE 30 minutes ago
FACET service, app, entity.name, env
LIMIT MAX
```

For production logs, inspect the matched service's `env` values first. Treat
production as `env LIKE 'prod%'` unless discovery shows another convention.

## 2. Search across all replicas and formats

- Search every replica, task, container, host, and revision in the window
  (facet by those fields when present). Absence from one worker's logs is not
  absence, and queue depth zero does not prove completion.
- Before concluding an identifier has no matches, search its literal form, its
  URL-encoded form, and a distinctive fragment. Verify the full identifier or
  corroborate the account ID before treating a fragment match as identity.
  A shared IP alone does not establish identity. Exhaust these telemetry
  checks before asking for browser evidence.
- Structured logs often store text in attributes rather than `message`, so
  query attribute fields directly (for example `filter_keys IS NOT NULL`).
  A log line from a fallback path does not by itself confirm a leak.

## 3. Extract and deduplicate errors

Filter error logs with:

```sql
level IN ('error', 'ERROR', 'Error')
```

- Before proposing a code or provider-endpoint fix, extract the exact
  exception class, HTTP status, message, and provider response. State missing
  evidence explicitly rather than inferring from a wrapper exception.
- For deduplicated error summaries, group by message or pattern after
  normalizing volatile tokens (timestamps, request IDs, UUIDs, memory
  addresses, parser object IDs, numeric offsets, generated IDs).
- New Relic Logs UI links drop filters: share the exact NRQL plus message ID.
- For CMC production shell access, use the established Copilot/ECS workflow.
  Do not suggest Kubernetes unless the user explicitly names Kubernetes.
