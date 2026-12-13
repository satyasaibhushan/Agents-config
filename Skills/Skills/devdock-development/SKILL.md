---
name: devdock-development
description: Run changed services, replicas, sandboxes, and routing through DevDock.
---

# DevDock development

Deployed pods and dev sessions are separate. Inspect `list`, `status`, and `checkout` first. Reuse healthy sessions; when told not to restart, adopt instead of `restart`/`build_start`. Never bypass DevDock with direct infra changes.

Use `start` for a stopped dev session on an existing pod. Use `build_start` for a missing deployment or changed image dependencies. Check `.env` on the owner first. A new replica needs `devspace run sync_env` in its own checkout.

- Follow `operation_status` to completion. Check exec exit codes, ready replicas, stable restart counts, mounted routes and synced files inside the pod.
- Check dependency Services and EndpointSlices. A stale ClusterIP with no endpoints blocks UAT-US fallback. Ask before `destroy`.
- If a build hangs before Helm, compare `lastContext.namespace` in `.devspace/cache.yaml` to the target. After two pod losses, stop retrying. Check termination events and process RSS in `/proc/<pid>/status`.
- Run on the owning `instance`. Preserve dirty or unrelated checkouts. Route only the relevant services to `saibhushan` and confirm the request reached the pod in logs. `/auth` proves OIDC only.

Read [operations](references/operations.md) before moving a deployment, remote sign-in, replica work or a ticket sandbox. It also lists routes and node hours. For off-hours starts, follow `slack-operational-context` with explicit approval and an end time. Never bypass the schedule.
