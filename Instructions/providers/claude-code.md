## Claude Code runtime notes

- Cross-provider delegation in T3 Code uses `delegate_task` (`isolation: "worktree"`
  for file edits). Outside T3, use the `codex-implementation`, `codex-review`,
  and `codex-computer-use` skills (or `codex exec -s read-only` directly) to
  call Codex CLI.
- If editing agents shared a checkout, re-run the combined checks and compare
  `git status` against each agent's claimed files.
- On devbox and vmockbox, the development permission policy denies reading
  `**/*.log` everywhere, including the scratchpad. Write run output there as
  `*.out` so `Read`, `tail`, and `grep` can follow it.

## Waiting on long work

- Never wait in a `sleep` or polling loop. Run full suites and anything that may
  pass 10 minutes with `run_in_background`, then continue or end the turn; the
  completion notice brings you back.
- For pods, endpoints, and logs, use the tool's own wait (`kubectl wait`,
  `devdock_wait`, Monitor) with a timeout under 600s, and exit early on failure
  states. If it times out, wait once more only if it was still progressing.
