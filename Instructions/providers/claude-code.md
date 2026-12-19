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

Don't wait in `sleep` loops. They block the turn and often hit Bash's
10-minute limit (600s) with nothing to show for it. A lone `sleep` followed by
another check is the same loop.

- If you started a shell task with `run_in_background`, Claude Code notifies
  you when it exits. Do work that doesn't need its result; if nothing else can
  move, end the turn and pick up on the notice. A subagent whose caller needs
  the result in this run should run it in the foreground instead. Never wait
  for a background task from Bash: no `sleep` loop over its output file, no
  `pgrep`, `ps` or `kill -0` loop, no loop for a marker in its output. Read
  the output file once, after the notice.
- Run a test in the foreground with an explicit `timeout` only when it
  reliably finishes well under 600s, like one file or one class. Full suites,
  and any suite that has run long under load, go through `run_in_background`.
  A foreground run that passes 600s gets killed.
- For a pod, an HTTP endpoint, or a log line, use the tool's own wait first:
  `kubectl wait` or `kubectl rollout status`, `devdock_wait` where it exists,
  or the Monitor tool for logs. Give it a timeout under 600s (for example
  `--timeout=540s`). For PR checks in T3, use `watch_pull_request`; for
  another thread's run, use `t3_thread_wait`. Only if nothing fits, write one
  loop with a deadline well under 600s, checks at least 20s apart, and an exit
  on failure (`CrashLoopBackOff`, `Error`, `Failed`) so a crash shows up at
  once.
- If the deadline passes, show the last status (pod phase, HTTP code, last
  log lines) and whether it was still moving. If it was, one more wait is
  fine; say what changed. If nothing changed, stop and report.
