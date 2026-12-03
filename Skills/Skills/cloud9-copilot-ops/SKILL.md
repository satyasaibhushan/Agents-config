---
name: cloud9-copilot-ops
description: Update AWS Copilot service environment files and run staging/UAT operational tasks through AWS Cloud9 boxes via Nook. Use when adding or changing service env vars across environments, deploying via Copilot, or touching S3 .env files.
---

# Cloud9 and AWS Copilot Ops

Use this skill when updating service `.env` values or running AWS Copilot
operations on VMock's Cloud9 boxes.

## Accessing Cloud9

Open the Cloud9 IDE through `nook` MCP in the **Work** space (see
`nook-browser`). Identify the right IDE by title before running any command:

- **`Copilot CMC`:** CMC backend services (`acs-org-management`,
  `acs-jobs-management`, `cmc-*`, etc.).
- **`Copilot-WebUIAdmin`:** Frontend admin/UI services (`org-ui`,
  `career-service-ui`, etc.).

## Updating environment variables

Always inspect and use the Cloud9 box's existing `./update-env.sh` (or
`.update-env`) helper script instead of writing raw `aws s3 cp` upload
commands.

1. Read the existing S3 `.env` keys for the target service first so key names
   and prefixes match reality (for example, `webuiadmin` frontend S3 `.env`
   files use `VITE_*` without a `VMOCK_` prefix).
2. Confirm which environments need the change (typical CMC set: `uat-us`,
   `staging-us`, `prod-us`, `prod-uk`) and match environment-specific URLs
   (`api-uat-us-cmc.vmock.dev`, `api-staging-us-cmc.vmock.com`,
   `api-prod-us-cmc.vmock.com`, `api-prod-uk-cmc.vmock.com`).
3. Upload using the helper script. Pass `-d N` when updating env vars without
   triggering a redeploy:

   ```sh
   ./update-env.sh -e <env> -a <app> -s <service> -d N
   ```

   Trigger a redeploy only when explicitly requested.
4. Verify the updated keys exist in each target environment without printing
   secret values.

## Cleanup and safety

- Updating shared/live env files or triggering deploys is a shared write:
  confirm scope and exact values before mutating unless already authorized.
- Remove any temporary local `.env` copies created on the Cloud9 box as soon
  as uploads finish, because they hold secrets.
- Close the Nook Cloud9 tab when done.
