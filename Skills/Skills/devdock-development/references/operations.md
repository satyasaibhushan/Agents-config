## Replica caveats

- A new replica worktree does not inherit the parent checkout's `.env`; confirm or sync `.env` inside the replica worktree before starting.
- When `replica_create` uses `ownImage`, check `operation_status` or build logs before `devdock_wait`. An immediate `STOPPED` status does not mean no build is running, so do not fire a duplicate `build_start`.
- For PHP/Apache replicas, if alias ingress rewrites `/<replica-id>/` to `/<parent-path>/` while Apache aliases only `/<replica-id>`, external URLs return Apache 404. Check `VMOCK_OPS_APP_NAME` and Apache `Alias` directives, and test in-pod against `localhost` before blaming app code.

## Machines

DevDock links machines such as the laptop and a Linux workspace. `instances` lists them with online and auth status. Every tool takes an optional `instance` UUID (omit for the MCP host). Each machine has its own checkout; linking copies no code or `.env` files.

One machine owns each deployment. Run lifecycle actions, logs, and terminals on the owner. Calling another machine fails with `owned by instance`; do not retry there. When more than one machine is online, `replica_create` needs an explicit `instance`.

Move a deployment only when the user asks:

1. Run `move_plan` with repo, workload, and target UUID to check owner, reachability, live dev session, branch/commit/dirty state on both checkouts, and follow-up.
2. Warn the user if checkouts differ in branch or commit, or if the source has uncommitted changes (the target runs its own code, so those changes do not move).
3. If the owner is unreachable, confirm it is really gone before taking over the claim; an offline laptop may still be running it.
4. Run `move`. A reachable owner stops its dev session and releases the claim while keeping the deployment; a live session starts on the target (with build + start if commits differ). Pass `followUp` only to override. Track the returned operation with `operation_status`.

### Remote sign-in from the work laptop

When DevDock OIDC (`localhost:8040`) or AWS PKCE (`localhost:8010`) fails or expires on a remote Linux workspace (such as `vmockbox`), sign-in must run in a browser on the Mac because DevDock's linked daemon (`syncSignIns()`) SSH-forwards Mac `localhost:<port>` to the remote host while sign-in is pending.

If the work laptop is linked and reachable (`t3_environment_links`), delegate to it (`delegate_task` with `target.environmentId`):

1. Call `devdock_instances` on the laptop and confirm the remote peer (for example `sai-dev` / `vmockbox`) is **online**. The Mac daemon reconnects every 15s and only forwards ports while online.
2. Confirm no local Mac DevDock sign-in is using ports `8010` or `8040`.
3. Run `devdock_aws_login` and/or `devdock_auth_login` with `instance: <remote-uuid>` from the laptop.
4. Poll `devdock_auth_status` with that `instance` UUID until `awsLoginUrl` or `loginUrl` appears.
5. Open the URL on the Mac via `nook` (`nook-browser`: named `workspace` and `logins: "Work"`). Never sign out or revoke sessions in `Work`. Opening the URL on the remote host will not reach the callback listener.
6. If the IdP asks for MFA or consent, call `nook` `handoff` and surface the link (or report the block if the user is away). Never bypass auth checks or copy tokens across machines.
7. Poll `devdock_auth_status` with `instance` until AWS and OIDC both report `ok` (AWS login times out after 190s; restart from step 3 if needed), then close the Nook tab.

If no work laptop is reachable or the remote peer is offline, report the auth block and stop.

## Sandboxes

A sandbox is a per-ticket preview: only the ticket's PRs run in it and all other services fall back to UAT-US. Each sandbox leases one namespace from a fixed pool, and its URLs come from that namespace's ingresses. The personal namespace `saibhushan` appears as the default sandbox; keep using regular tools for it.

Every mutation requires `actor` (a short caller name like the ticket key or `agent`, shown in the activity log). `logs` and `run` accept `sandbox`; `run` also requires `actor`.

1. Run `sandbox_list` first and reuse the ticket's existing sandbox. Rebuild expired ones with `sandbox_build`; never create a duplicate.
2. Create asleep by default. Wake only right before verifying and sleep when done. The controller sleeps idle sandboxes after 30 minutes and expires them after 1 day unused.
3. The controller rebuilds on new PR pushes; check `sandbox_status` for `deployedSha` before verifying instead of rebuilding manually.
4. Delete a sandbox only when asked or when the ticket is done. Merging does not delete it.
5. A full pool or a member held by a live dev session fails the operation. Report it; never free another ticket's slot.
6. Track build and wake operation IDs with `operation_status`.

## Environment hours

Dev and UAT-US pods run on EKS nodes that opsbot turns off. When they are off, nothing can deploy, start, or verify. Do not work around this by rescheduling onto always-on nodes or running dependencies elsewhere.

| When (IST) | What happens |
| --- | --- |
| 09:00 Mon-Fri | Nodes start |
| 22:30 daily | Nodes stop |
| 01:00, 03:00, 05:00, 07:00 daily | Nodes stop again if someone started them |
| 01:00, 07:00 daily | `-devspace` dev pods scale to 0 |
| 12:30-23:15, every 15 min | `-devspace` pods Available > 10h scale to 0 |

Scheduled stops are skipped within 105 minutes of the last start. Weekends are off from Friday 22:30 to Monday 09:00; daytime weekend starts stay up until 22:30.

Nodes are up when `kubectl get nodes -l workload=development,type=gp` lists Ready nodes (`type=mo` for UIs). If someone else started them, use that window. After nodes return, use `start`, not `restart`.

For off-hours bookings, follow `slack-operational-context`.

## Routing and verification

Run every changed repo in dev. Point the relevant env values to `saibhushan` so API calls hit dev pods, and preserve unrelated values. Inspect actual network requests and pod logs; a personal frontend URL can still call UAT, and a passing `/auth` only proves OIDC.

If another service's primary checkout is dirty or on an unrelated branch, leave it alone. Verify with a replica or override, or report the check as not run.

| Surface | Development | UAT-US |
| --- | --- | --- |
| Dashboard | https://dashboard-saibhushan.vmock.dev | https://dashboard-uat-us.vmock.dev |
| Admin / coach | https://admin-saibhushan.vmock.dev | https://admin-uat-us.vmock.dev |
| Candidate API | https://api-saibhushan-candidate.vmock.dev/<service>/ | https://api-uat-us-candidate.vmock.dev/<service>/ |
| CMC API | https://api-saibhushan-cmc.vmock.dev/<service>/ | https://api-uat-us-cmc.vmock.dev/<service>/ |
| Capabilities API | https://api-saibhushan-capabilities.vmock.dev/<service>/ | https://api-uat-us-capabilities.vmock.dev/<service>/ |

Confirm app routes and env config before using these URLs. Use DevDock checkout paths; do not invent localhost routes.

See [DevSpace guidelines](https://github.com/vmockinc/guidelines/tree/master/devspace) for deeper setup and routing details.
