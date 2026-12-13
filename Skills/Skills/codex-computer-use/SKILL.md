---
name: codex-computer-use
description: Verify native desktop app behaviour with Codex computer use.
---

# Codex computer use

Use only for native desktop apps/simulators when `nook-browser`, `qed-verify`, and T3 `preview_*` do not apply. In T3, prefer `delegate_task` (`providerInstanceId: "codex"`). Ask before disrupting apps, settings, or accounts. Never report unverified model names.

Before standalone use, verify `codex login status` on the execution host. Stop if authentication fails.

1. Write a self-contained prompt at `$PROMPT` in a temporary directory (launch, steps, screenshots, pass/fail, no disruption).
2. Run `codex exec -C "$PWD" -s workspace-write - < "$PROMPT" > "$REPORT"` (Codex's bridge; shell GUI tools are sandbox-blocked).
3. If the bridge requires approval, report the app and session ID. After approval, resume with `codex exec -C "$PWD" -s workspace-write resume <session-id> - < "$PROMPT" > "$REPORT"`.
4. Inspect the report and screenshots. Report errors directly.
