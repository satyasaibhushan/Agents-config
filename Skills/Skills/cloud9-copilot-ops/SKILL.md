---
name: cloud9-copilot-ops
description: Update Copilot environment files or deploy staging services through Cloud9.
---

# Cloud9 Copilot ops

Open Cloud9 via `nook` (`Work` space, `nook-browser`). Match IDE title first: `Copilot CMC` (`acs-*`, `cmc-*` backends) or `Copilot-WebUIAdmin` (`org-ui`, `career-service-ui`).

Use `./update-env.sh` (or `.update-env`), never raw `aws s3 cp`:
1. Read existing S3 `.env` keys (`webuiadmin` uses `VITE_*`, no `VMOCK_` prefix).
2. Confirm envs (`uat-us`, `staging-us`, `prod-us`, `prod-uk`) and URLs (`api-uat-us-cmc.vmock.dev` for UAT, `api-<env>-cmc.vmock.com` elsewhere).
3. Run `./update-env.sh -e <env> -a <app> -s <service> -d N` (redeploy only when asked).
4. Verify keys exist without printing secrets.

Confirm scope/values before shared writes or deploys. Delete temp `.env` copies immediately; close Cloud9 tab.
