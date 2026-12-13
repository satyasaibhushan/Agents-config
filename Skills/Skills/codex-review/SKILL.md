---
name: codex-review
description: Run an independent Codex code review and verify its findings.
---

# Codex review

In T3, prefer `delegate_task` (`providerInstanceId: "codex"`, `role: "review"`) over `codex review`. Treat output as evidence, not authority; never report unverified model names.

Standalone CLI:
1. Write a read-only prompt at `$PROMPT` in a temporary directory asking for severity, file:line, failure mode, and fix direction (no edits).
2. Run `codex -C "$PWD" review --uncommitted - < "$PROMPT" > "$REPORT"` (or `--base <branch>` / `--commit <sha>`).
3. Verify each finding against code; separate confirmed issues from unverified suggestions, or state what target was clean.

Report CLI failures. Do not switch providers without approval.
