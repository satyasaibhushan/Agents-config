## Write the claims

Name the concrete data and one observable outcome per claim. Use fresh values every time a claim creates data. Reuse the wording of a known route for the same flow so QED can match it when the email or numbers change.

Write `claims.json` (an array) in a scratch directory:

```json
[
  { "label": "login", "gate": true, "app": "student", "env": "https://dashboard-uat-us.vmock.dev/login", "fresh": true,
    "claim": "Student Test User at test-<unique>@maildrop.cc can log in with their password and reach their dashboard",
    "mailbox": "test-<unique>", "hints": "hints/student-feedback.md" },
  { "label": "invite", "app": "admin", "env": "https://admin-uat-us.vmock.dev/", "mailbox": "qed-inv-21",
    "claim": "An admin can invite new student Qed Probe with email qed-inv-21@maildrop.cc ...", "hints": "hints/admin-invite.md" }
]
```

Fields match `qed run` flags: `app`, `env`, `claim`, `mode` (`auto` default, `replay`, `explore`), `mailbox`, `hints` (relative to home), `fresh` (no saved session), `signedOut` (start signed out for signup or invite links). Mark real login `gate: true` so gates run first and skip the rest on failure, protecting the account's five login attempts from parallel failures.
