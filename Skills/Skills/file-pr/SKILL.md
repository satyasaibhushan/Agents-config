---
name: file-pr
description: Commit task work and open a primary or UAT pull request.
---

# File PR

Finish the requested work and isolate its diff. In T3 Code, `pull_request_*` (`pull_request_create` auto-links) takes precedence over `gh`.

1. Commit only task changes. Check the branch for an existing PR and inspect commit messages for prohibited references or trailers.
   On substantive PRs, get independent diff review from a different provider family and cap it at three rounds.
2. Use a short imperative title. Prefix ticket work with the key.
3. Lead with the problem in the user’s words. Explain what changed and give concrete test results.
4. Personal repos target the primary branch on `origin`. For work repos, run `git-pr <primary>` and open from the fork into upstream. Stop if the helper is missing. Resolve clear conflicts, preserve upstream work and rerun checks. Ask about product or ownership conflicts.
5. Work UAT PR (when asked): run `git-uat`, then open PR from `<branch>-uat` into `uat`.
6. Open for review unless a draft was requested. In T3, link PRs created elsewhere with `link_pull_request`. Use `merge-train` (`#pr-raising`) for self-merge blocks. Compare UAT failures to `uat` baseline. Run `babysit-pr` if asked, else return URL + one-line status.
