# Devbox

This host is a shared Linux devbox. Code checkouts live under `/srv/Code`
(the code root on this host), not `~/Code`: read the base code-structure
section with that substitution in mind.

Shared configuration lives at `/srv/Agents/Config`; workflows live at
`/srv/Agents/Workflows`. Read `/srv/Agents/Workflows/INDEX.md` before ticket work.
Both accounts use these same checkouts. `~/Agents/Config` and `~/Agents/Workflows`
are compatibility links to them. Apply configuration with
`/srv/Agents/Config/scripts/agents-config apply`.

## Verification concurrency

On this 6-core devbox, run one heavy build or full suite at a time, or up to
two targeted suites with two workers each (`--test-concurrency=2`,
`--maxWorkers=2`, or `playwright --workers=2`). Use `compute-run` to
serialize heavy jobs across worktrees. Prefer background completion over
foreground `sleep` or `tail -f` waits. Put scratch worktrees, throwaway clones,
and temporary package install caches under `/var/tmp` (SSD) instead of `/tmp`
(16 GiB RAM tmpfs).
