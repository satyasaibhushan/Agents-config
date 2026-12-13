---
name: migrate-memories
description: Triage leftover Claude and Codex memories and archive them.
disable-model-invocation: true
---

# Migrate memories

1. Run `agents-config plan --only memory` per host (`mac`, `vmockbox`, `devbox`). Leftovers: `~/.claude/projects/*/memory/*.md` (skip `MEMORY.md`) and `~/.codex/memories/` (`MEMORY.md`, `memory_summary.md`; check `raw_memories.md`/`rollout_summaries/` only if unclear). If empty, jump to step 4.
2. Triage into a one-line table (memory, rung, destination, action): 1 Architecture, 2 CI, 3 Rule (`~/Agents/Config/Instructions/fragments/` or `Skills/Skills/`, grep first), 4 Drop. Wait for approval.
3. Apply: rungs 1-2 for small personal-repo fixes, else `hindsight.submit_feedback`; rung 3 minimal general delta (no dates, session IDs, secrets, PII).
4. Move (never delete) leftovers preserving paths to `~/.local/state/agents-config/backups/<YYYYmmdd-HHMMSS>-memories/`. Run `agents-config apply --only memory` (plus `instructions`/`skills` if edited). Verify `plan --only memory` shows 0 on, 0 leftovers.
5. Report table, archive path, `git -C ~/Agents/Config status --short`; commit config edits, ask before pushing.
