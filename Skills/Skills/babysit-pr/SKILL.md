---
name: babysit-pr
description: Monitor a PR through Copilot review and CI until green.
---

# Babysit PR

Drive the PR until GitHub Copilot has no actionable findings and required checks pass, without growing scope. In T3 Code, `pull_request_*`, `ci_logs`, `ci_rerun`, and `watch_pull_request` take precedence over `gh`.

1. Identify the PR and latest head. Check existing review requests, unresolved threads and failed checks. Request Copilot only when authorized and no review is pending.
2. Verify findings against the current code. Compare UAT failures with the base and rerun confirmed infrastructure flakes. Fix in-scope issues and test them. Escalate after two failed attempts.
   Cap total review and fix rounds at three and escalate unresolved material findings.
3. Draft replies for rejected findings. Only post, resolve, push or request another review when authorized. Never close or merge without an explicit request.
4. In T3, finish authorized pushes, then call `watch_pull_request` and end the turn. Never poll. Outside T3 report outstanding checks.
5. When required checks pass and no actionable findings remain, call `unwatch_pull_request` before handoff. Report the PR URL, checks and review status. Low-severity suggestions alone do not require another review.
