---
name: qed-verify
description: Verify VMock UAT UI claims with QED and collect evidence.
---

# QED verify

Checkout: `~/Code/Personal/QED`. Home: `~/Agents/QED`. Verdicts: `proved`, `refuted`, `inconclusive` + video/manifest.

1. Write a `claims.json` array in a temporary directory with one observable behavior per claim with concrete data (fresh `qed-inv-<n>@maildrop.cc` when creating data). Fields: `app`, `env`, `claim`, `mode` (`auto`/`replay`/`explore`), `mailbox`, `hints`, `fresh`, `signedOut`, `gate: true` (runs login first so wrong passwords never burn attempts).
2. Run `pnpm --dir ~/Code/Personal/QED qed batch --file claims.json --concurrency 3 --markdown evidence.md` with concurrency at or below the machine's core count. The batch exits 2 if any claim is inconclusive, skipped, or fails to run, otherwise 1 if any claim is refuted, otherwise 0. For one claim, use `pnpm --dir ~/Code/Personal/QED qed run --app ... --env ... --claim "..."`.
3. Results:
   - `refuted` = app finding; report it.
   - `inconclusive` and `proved verdict set aside: ...` are never passes. Check manifest `reason` and `final-page.aria.yml` (not video). Rerun infra errors once; correct missing fixtures or clarify the claim.
   - Debug once with `--trace` or `"trace": true` in the batch entry. Open the trace with `npx playwright show-trace trace.zip`. Traces can hold session cookies, so never attach one.
   - `Tab`/`Shift+Tab` flows may be inconclusive: verify via `nook-browser` or T3 `preview_*`.
   - Never edit map, routes, or hints to make a claim pass.
4. Review `evidence.md` before sharing (attach video/`screens/` if needed). Never paste secrets/sessions.

Read [Write the claims](references/operations.md) for a JSON example.
