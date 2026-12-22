---
name: vmock-dev
description: Find the right VMock repo and use the dotenv, database, and test helpers.
---

# VMock development

## Repositories

New frontend repos replacing legacy ones: jobs-ui (admin) is
`career-service-ui`, dashboard (student) is `candidate-dashboard-ui` (staging
and feature branches off `master`), employer-ui is `org-ui`. Shared
`@vmockinc/*` packages live in `ui-support`, pinned by consumers at a git SHA;
it has no `uat` branch, so compare from the pin in the consumer's `package.json`.
Employer, org, CRM, and branding backend work is in `acs-org-management`; jobs
in `acs-jobs-management`. For AWS Cloud9 Copilot env updates and staging
deploys, use the `cloud9-copilot-ops` skill (`./update-env.sh`, never raw
`aws s3 cp`).

## Dotenv files and databases

Use `env-keys <file> [glob]` for names and `env-hosts <file>` for masked endpoints.
Use `env-set <file> <KEY>` with `--replace-suffix <old> <new>` for routing edits,
`--value <value>` for public values, or `--stdin` for a value from a secret source.
For a DevSpace replica, run `devspace run sync_env` in its checkout.

Read-only DB profiles such as `live.read` cannot `CREATE TEMPORARY TABLE`;
inline lists with `IN (...)` or `UNION ALL SELECT`.

## Tests

- Before E2E, verify that required services respond on their ports and set a
  fail-fast flag such as `--max-failures`.
- For Moon downstream probes on shared hosts, use
  `moon exec --ci true --on-failure bail` and verify that dev, E2E, and DB
  tasks are excluded.
