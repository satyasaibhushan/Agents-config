## Reliable interaction patterns

- **Snapshot, then act:** run `snapshot`, then `clickElement`, `fill`, or `press` by ref. Verify with `expect`, not sleeps.
- **Visible overlays vs `aria-hidden`:** if `clickElement` says a button is covered by an element with the same accessible name (common on Workday and custom forms), click the visible `role="button"` overlay instead of forcing the hidden button.
- **Truncated snapshots:** bounded snapshots can drop sticky buttons (`Apply`, `Submit`) or receipts (`Applied`). Re-check with a narrower `selector` or higher `maxNodes` before calling something missing.
- **File uploads:** after `uploadFile`, verify the attached filename appears and async upload finishes before Submit. `uploadFile` cannot reach inputs inside iframes or shadow DOM; fill the frame directly or hand off for Sai to pick the file.
- **Passwords and sensitive inputs:** use the vault for passwords. `snapshot` masks password, card, and one-time-code fields as `value hidden`; never read them back with `evaluate`.
- **Gmail mutations revert on reload:** the content blocker can block `mail.google.com/generate_204`, so Gmail treats itself as offline and drops archives after the toast. Check `blocker_log`, then `set_blocking` off for `mail.google.com` and retry.
- **Network first:** on office Wi-Fi, Greenhouse, Lever, iCIMS, and TurboHire can TLS-reset (`curl` exit 35, "network connection lost"). Check `network` and `console` and report a network block before blaming Nook or retrying.
- **Cleanup:** close tabs you opened once done unless Sai asked to keep them or a hand-off is pending.
- **Job searches:** when the search names an employer careers URL, recommend only roles from that source. Verify that each role appears in its current results and has an application control. Hidden save-job accessibility text is not vacancy status, so read closure text in context.
