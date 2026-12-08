---
name: nook-browser
description: Automate authenticated web flows through the local Nook browser MCP (Work Gmail, Cloud9, VMock admin, external portals) while avoiding known focus, snapshot, upload, and session traps.
---

# Nook Browser Automation

Use the `nook` MCP for authenticated web flows on macOS: Work Gmail, AWS
Cloud9, VMock admin/UAT pages, and external job or vendor portals. (`gmail`
MCP is personal Gmail only; Work Gmail lives in Nook.)

You do the work. Sai only unblocks: a sign-in, a captcha, a two-factor
prompt, a payment, or a choice only Sai can make. Everything before and after
that step is yours.

## Workspace: name it, keep it

- Pass `workspace` with a stable name for the task (for example
  `job-holds`) on your first call, and on the first call after any reconnect.
  The client closes an idle MCP connection about two minutes after a turn
  ends. Nook keeps a dropped connection's tabs, tab names and cookies, and the
  next connection that passes the same `workspace` takes them over.
- Lost the name? `getTabList` with no tabs lists the workspaces left by
  dropped connections.
- Parallel workers on one connection each pass their own `tab` name. Workers
  on separate connections use separate workspace names; two live connections
  cannot share one.
- Budget: at most 10 tabs per workspace and 30 in the Agent space. Reuse a
  named tab with `navigateToURL` and close tabs when a step is done.

## Logins

- Pick the space with `logins` on the first `navigateToURL` or `createTab`:
  - **`Work`:** Work Gmail, AWS Cloud9, VMock admin/UAT/staging portals.
  - **`Personal`:** personal web apps, personal Gmail (when browser access is
    needed), job portals.
  - **`New Space`:** the LinkedIn Scout account.
- The copy is one way and shares the server session: **never** sign out,
  visit logout URLs, or revoke sessions in a copied space, because that signs
  Sai out too.
- After Sai signs in to a site in the logins space, call `refresh_logins`
  (optionally with `domain`) and reload the tab. Tabs stay open.
- **Gmail multi-tab quirk:** if Gmail in a second tab lands on a signed-out
  account chooser, close the task's tabs and open Gmail as the first tab of
  the workspace.

## Hand-off: when only Sai can go on

1. Keep the blocked tab in your workspace in the Agent space. Never move the
   work to Personal, another space or a T3 preview.
2. Call `handoff` with the `tab` (or the current tab) and a one-sentence
   `reason`.
3. Show Sai the Markdown link it returns, as is, with the reason. The link
   opens that tab in Sai's Nook window. If the link does nothing, Sai can open
   the Agent space and the folder named in the reply. `getTabList` also gives
   each tab's `link`.
4. A handed-off tab survives idle closing and a dropped connection. When Sai
   says it is done, continue in the same tab (pass `workspace` if you
   reconnected) and call `handoff` with `release: true`.

## Reliable interaction patterns

- **Snapshot, then act:** `snapshot`, then `clickElement`, `fill` or `press`
  with a ref. Check outcomes with `expect`, not sleeps.
- **Visible overlays vs `aria-hidden` controls:** if `clickElement` reports a
  button is covered by another element with the same accessible name (common
  on Workday and custom forms), click the visible `role="button"` overlay
  instead of forcing a click on the hidden button.
- **Truncated snapshots:** bounded snapshots can drop sticky controls
  (`Apply`, `Submit`) or post-submit receipts (`Applied`). Before reporting a
  control or confirmation missing, check with a narrower `selector` or a
  higher `maxNodes`.
- **File uploads:** after `uploadFile`, confirm the page shows the attached
  filename and finishes any asynchronous upload before Submit. `uploadFile`
  does not reach inputs inside an iframe or shadow DOM; for those, fill the
  frame directly or hand the tab off for Sai to pick the file.
- **Passwords and sensitive inputs:** use the vault for passwords. `snapshot`
  shows filled password, card and one-time-code fields as `value hidden`;
  never read them back with `evaluate`.
- **Network first:** on office Wi-Fi, Greenhouse, Lever, iCIMS and TurboHire
  can TLS-reset (`curl` exit 35, "network connection lost"). Check `network`
  and `console` and report a network block before blaming Nook or retrying.
- **Cleanup:** close tabs you opened once the task is complete, unless Sai
  asked to keep them or a hand-off is pending.
