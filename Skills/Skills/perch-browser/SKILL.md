---
name: perch-browser
description: Automate web flows in Ardia with Perch browser MCP, only when asked for Ardia or Perch.
---

# Perch browser

Sai is trying out Ardia. Use `perch` MCP only when Sai asks for Ardia or Perch in the task. Otherwise keep using the usual browser tools, `nook` included. If Perch fails, say so with the error instead of switching to Nook.

Workspaces:
- Pass a stable `workspace` on the first call and after a reconnect. Parallel workers: a distinct `tab` name in one workspace, or a workspace each. Close tabs when done.
- Without `logins`, a workspace is a separate hidden browser that starts signed out. With `logins` set to a space name, tabs open in the background in that space's own profile, already signed in: never sign out, open logout URLs, or revoke sessions.
- Pass `machine` (`mac` or `devbox`) to run a workspace on the other machine. Prefer the devbox for long or parallel work.

Acting:
- `snapshot` -> act by ref (`clickElement`, `fill`, `press`) -> `expect`. If an action's outcome is unknown, read `action_receipt` and the page before repeating it.
- Only the person can sign in, solve a captcha, pay or choose: call `handoff` with the tab and one sentence, show its Markdown link exactly as returned, and resume in the same workspace.
- LinkedIn is read and draft only. Sai sends messages, invitations and posts; do not work around the refusal.
- Never read back passwords, card details or one-time codes.
