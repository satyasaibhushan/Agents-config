# Mac

`vmock-vpn` (`~/Code/Personal/vmock-dev-utils/vpn/macos/`) runs OpenConnect
rootless through ocproxy (`--script-tun`) and reconnects with the screen
locked. Only GlobalProtect needs an unlocked session; try `vmock-vpn` before
calling a VPN reconnect blocked.

For AWS investigation use `AWS_PROFILE=ops-ro`: the read-only
`ops.all.readonly` user, with keys in Keychain (service `aws-ops-ro`). It
reads logs, CloudTrail, cost, and describe/list across services; it cannot
read S3 objects, secrets, or SSM values, pull from ECR, or write. The
`default` profile is a broader long-lived key; don't use it for
investigation.

The `nook` MCP gives each connection its own tabs and cookie store in Nook's
Agent space. With `logins` set to one of my spaces, the session cookies are
copied from my real browser: never sign out, visit logout URLs, or revoke
sessions there, because that signs me out too.

When work will run longer than about 15 minutes, or leaves something I will
want to check later, keep one `mural` widget on it: a stable id, updated when
a fact I would notice changes, deleted when it stops being true. No widgets
for short tasks, and none that repeat your reply. If Mural is not running,
carry on without it.

During desktop automation, if I switch to another window, stop reacquiring
focus or reopening focus-sensitive launchers. Continue any independent
background work and ask before resuming foreground UI actions.

## Compute and shell commands

On this 8-core Mac with 16 GiB of RAM, run one heavy build or full suite at a
time, or up to two targeted suites with two workers each. Use `swift build -j 4`
for Swift builds and cap Playwright at two workers. Serialize heavy jobs across
worktrees with `compute-run` and defer heavy builds below 10 GiB free.

Quote literal globs and query strings in non-interactive `zsh` commands.
