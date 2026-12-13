---
name: codex-implementation
description: Delegate bounded code patches to Codex and inspect the diff.
---

# Codex implementation

In T3, prefer `delegate_task` (`providerInstanceId: "codex"`, `isolation: "worktree"`) over `codex exec`. Never report unverified model names.

Standalone CLI (bounded patches):
1. Run `git status --short` to note user edits to preserve.
2. Write a self-contained prompt at `$PROMPT` in a temporary directory: repo path, goal, acceptance criteria, exclusions, verification commands, preserve user edits, no commit/push/deploy/global config.
3. Run `codex exec -C "$PWD" -s workspace-write - < "$PROMPT" > "$REPORT"`.
4. Inspect `git status`/`git diff`, verify yourself, revert only Codex mistakes; stop on unrelated edits.

Report CLI failures. Do not switch providers without approval.
