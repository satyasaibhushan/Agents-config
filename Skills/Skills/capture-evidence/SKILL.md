---
name: capture-evidence
description: Deprecated legacy verification flow for the Cursor worker sai-verifier. Use qed-verify, nook-browser, or T3 preview_* instead.
disable-model-invocation: true
---

# Capture evidence (deprecated)

The old `sai-verifier` Cursor worker flow (`/srv/Code/agent/verification/bin/cursor-run.py`
and FFmpeg `x11grab`) is retired. Do not use it unless the user explicitly asks
for `sai-verifier`.

Use the current verification path instead:

- **VMock UAT UI claims and video evidence:** `qed-verify`
- **Authenticated internal web apps (Work Gmail, Cloud9, VMock admin, external portals):** `nook-browser`
- **Shared interactive browser checks or recordings in T3:** `preview_*` tools
- **Native macOS desktop apps:** `codex-computer-use`
