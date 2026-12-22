---
name: nook-browser
description: Automate authenticated macOS web flows with Nook browser MCP.
---

# Nook browser

Use `nook` MCP for authenticated macOS web flows (Work Gmail, Cloud9, VMock, external portals). Hand off only for sign-in, captcha, 2FA, payment or a user decision.

Workspaces and logins:
- Pass a stable `workspace` on first call and reconnects (~2m idle drop; Nook keeps tabs/cookies; `getTabList` lists dropped workspaces). Parallel workers: distinct `tab` on one connection, distinct `workspace` across connections. Cap: 10 tabs/workspace, 30 in Agent space; reuse and close tabs when done.
- Set `logins` on first `navigateToURL`/`createTab`: `Work` (Work Gmail, Cloud9, VMock), `Personal` (personal/job portals), `New Space` (LinkedIn Scout). Never sign out, open logout URLs, or revoke sessions. After user sign-in, call `refresh_logins` and reload. If Gmail tab 2 hits account chooser, close only your task tabs and open Gmail as tab 1.
- If a new OAuth tab lands on a signed-out account chooser although the target `logins` space is already signed in, call `refresh_logins` for that `domain` and reopen the original OAuth entry point before requesting a `handoff` for manual sign-in. Hand off only if authentication still needs the user.

Handoff and interaction:
- Keep blocked tabs in Agent space; call `handoff` (`tab`, one-sentence `reason`), return exact Markdown link. Resume with same `workspace` and `handoff` `release: true`.
- A delegated child's Nook connection closes with its thread and takes its tabs. Stage handoff tabs (captcha, final submit) from the parent thread, or return the URL and form answers for the parent to reopen.
- `snapshot` -> act (`clickElement`/`fill`/`press`) -> `expect` (no sleeps). Use the vault. Never read back passwords, card details or one-time codes.

Read [Reliable interaction patterns](references/operations.md) for overlay buttons, truncated snapshots, `uploadFile`, office Wi-Fi TLS resets, and job searches.
