---
name: merge-train
description: Raise VMock PRs through #pr-raising for teammate ownership (avoiding GitHub self-merge blocks), batch-merge approved UAT/staging PRs, and coordinate in #cmc-deployments-team.
---

# Merge Train

Use this skill when raising VMock PRs through `#pr-raising` so you can merge
them without self-merge blocks, batch-merging approved UAT/staging PRs, or
coordinating merges in `#cmc-deployments-team`.

## 1. Raising a PR via `#pr-raising` (`C0BHZSMFZB4`)

VMock repos block merging a PR you raised yourself. To have the `pr-raiser`
bot (`U0BHTC2E42F`) open the PR under another team member's identity:

1. Push the branch to your fork (`git-pr` for primary or `git-uat` for UAT;
   see `file-pr`).
2. Post **only** the bare GitHub compare URL in `#pr-raising` (`C0BHZSMFZB4`),
   with no extra text, tags, or ticket prefix:

   - Single PR:
     `https://github.com/vmockinc/<repo>/compare/<base>...satyasaibhushan:<repo>:<branch>`
     (`?expand=1` is optional).
   - Paired `master` and `uat` PRs in one message:

     ```text
     • *`master`*: <https://github.com/vmockinc/<repo>/compare/master...satyasaibhushan:<repo>:<branch>>
     • *`uat`*: <https://github.com/vmockinc/<repo>/compare/uat...satyasaibhushan:<repo>:<branch>-uat>
     ```

3. Read the bot's reply in that thread (~3 seconds later: `:rocket: Opened PR #<n>`)
   to get the PR URL, and link it in T3 with `link_pull_request`.

## 2. Requesting merges in `#cmc-deployments-team` (`C043639SVEY`)

When asking leads to merge PRs:

- Batch related PRs in a single message tagging `@Soham` (`U02LW4L5AH1`)
  and/or `@Shabbir` (`U02LS4K29KQ`):
  `<@U02LW4L5AH1> Please merge:` followed by bulleted `/pull/<n>` links.
- State the target when relevant (`uat`, `staging` / `master`, or `live`), and
  include any companion env-var changes in the same message.
- Respect the promotion order: `uat` -> `staging` (`master`) -> `live`.
  Confirm UAT verification before asking to merge to `master` / staging.

## 3. Batch-merging teammates' PRs

When asked to merge a list of PRs (for example, from a Slack screenshot or
thread):

1. Check each PR's base branch, mergeability, approvals, and status checks.
2. Use **merge commits** into `uat` unless recent history in that repo shows
   squash merges.
3. If non-required checks fail on a `uat` PR, compare them against the `uat`
   base branch before blocking. Call out pre-existing base failures explicitly.
4. Do not approve under Sai's account unless he explicitly tells you to; if
   approvals are missing, merge the eligible ones and list which PRs still
   need approval.
5. Check whether any merged PR adds new env vars; if so, note them or update
   them via `cloud9-copilot-ops` when asked.
6. Confirm in the `#cmc-deployments-team` thread with a short reply (`"All N
   are merged."` or `"<PR> merged."`) and a ✅ reaction once authorized.

## Write boundary

Posting to Slack, approving PRs, and merging PRs are shared writes: only run
them when explicitly asked in the current request, otherwise draft the exact
Slack message or merge plan in chat first.
