---
name: slate
description: Publish, read, and manage standalone HTML artifacts on Slate.
---

# Slate

Stage standalone HTML in the OS temp directory. Publish privately and return the Slate URL. Keep project source in its repository.

Approval and fallback:
- Ask immediately before `slate upload` unless publishing is already authorized. Keep drafts private by default; pass `--public` only when asked and free of work/private data.
- If Slate is unavailable, unauthenticated, or local-only output is requested, keep HTML in the OS temp directory, return that local temp file path, and state why.

Commands (`npx github:satyasaibhushan/Slate` if missing):
- Check auth: `slate whoami`. If unauthenticated, do not log in; ask user to run `slate auth set <key>` (local fallback for new artifacts; stop for existing drafts).
- Read via `curl` only (no browser/web fetch): append `/raw` once. Only send credentials to the verified Slate origin. Use `Authorization: Bearer` (`$SLATE_API_KEY` or `~/.slate/credentials.json`); `curl -fsSI` checks `X-Slate-Draft-Id`/`X-Slate-Draft-Version`. Report 401/404 directly.
- Write/manage: `slate upload ./draft.html --description "label"` (same file updates the draft and retains visibility, `--new` creates a draft, `--private` restores privacy), `slate list`, `slate disable <id>`, `slate delete <id>` (disable/delete only if asked).
- Static HTML only: no JS, forms, iframes/embeds/objects, meta-refresh, `<link>`, secrets, local paths; check `validateHtml` (`src/html-policy.js`).
