---
name: nook-browser
description: Automate authenticated web flows through the local Nook browser MCP (Work Gmail, Cloud9, VMock admin, external portals) while avoiding known focus, snapshot, upload, and session traps.
---

# Nook Browser Automation

Use the `nook` MCP for authenticated web flows on macOS: Work Gmail, AWS
Cloud9, VMock admin/UAT pages, and external job or vendor portals. (`gmail`
MCP is personal Gmail only; Work Gmail lives in Nook.)

## Spaces and session safety

- Pick the right Nook space via `logins`:
  - **`Work`:** Work Gmail, AWS Cloud9, VMock admin/UAT/staging portals.
  - **`Personal`:** Personal web apps, personal Gmail (when browser access is
    needed), job portals.
- Cookies copied from the user's real browser share the underlying server
  session: **never** sign out, visit logout URLs, or revoke sessions in a
  copied space, because that signs the user out too.
- **Gmail multi-tab quirk:** If Gmail opened in a second tab lands on a
  signed-out account chooser, close the prior task tabs and open Gmail as the
  first tab of a fresh session in that space.

## Reliable interaction patterns

- **Visible overlays vs `aria-hidden` controls:** If `clickElement` reports a
  button is covered by another element with the same accessible name (common
  on Workday and custom forms), inspect whether the underlying button is
  `aria-hidden`. Click the visible `role="button"` overlay normally instead of
  forcing a click on the hidden button.
- **Truncated snapshots:** Bounded accessibility snapshots can drop sticky
  controls (`Apply`, `Submit`) or post-submit receipts (`Applied`). Before
  reporting a control or confirmation missing, verify with a targeted locator
  or wider page check.
- **File uploads:** After `uploadFile`, confirm the page displays the attached
  filename and finishes any asynchronous upload before clicking Submit. After
  Submit, wait for a posting-specific confirmation or visible validation error
  before navigating away. Note `uploadFile` cannot currently target inputs
  inside an iframe directly; check whether the input is inside a frame before
  retrying.
- **Passwords and sensitive inputs:** Inspect the visible Sign In control
  before entering credentials. Never print populated `input[type="password"]`
  values, and avoid taking verbose snapshots while a password field is filled.
- **Tab cleanup:** Close tabs you opened once the task is complete unless the
  user asked to keep them open.
