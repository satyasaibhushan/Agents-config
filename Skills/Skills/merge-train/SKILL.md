---
name: merge-train
description: Raise VMock PRs through Slack, coordinate merges, and batch-merge.
---

# Merge train

Slack posts, approvals, and merges are shared writes: run only when explicitly authorized, else draft first. In T3, prefer `pull_request_*` tools over `gh`.

1. Raise via `#pr-raising` (`C0BHZSMFZB4`) to avoid self-merge blocks: push via `git-pr`/`git-uat`, post only the bare compare URL `https://github.com/vmockinc/<repo>/compare/<base>...satyasaibhushan:<repo>:<branch>`, read `pr-raiser` (`U0BHTC2E42F`) thread reply, call `link_pull_request`.
2. Draft merge requests for `#cmc-deployments-team` (`C043639SVEY`) in chat for Sai to post; never post there yourself: batch `/pull/<n>` links tagging `<@U02LW4L5AH1>` (`@Soham`) / `<@U02LS4K29KQ>` (`@Shabbir`), state target (`uat` -> `staging`/`master` -> `live`) and companion env changes; verify UAT before `master`.
3. Small UAT PRs can get the second approval from Evaluate PR (`U0CDDL741GD`) in `#pr-check` (`C0CUMMJUWEB`): post bare PR URLs, one per line, no extra text. Slack MCP posts carry an app footer that Evaluate PR ignores, so draft the URLs in chat for Sai to paste.
4. Batch-merge: check base, mergeability, approvals, checks; merge commits into `uat` unless repo squashes; compare non-required `uat` failures to `uat` base; never approve as Sai unasked; flag new env vars (`cloud9-copilot-ops`).

For a pair, send one message with a labelled compare link per line. Use `<branch>` for `master` and `<branch>-uat` for `uat`. Verify each merged PR before confirming in the original thread or reacting, and only post when asked.
