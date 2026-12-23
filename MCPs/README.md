# MCP Config

`servers.json` is the canonical MCP source of truth for:

- Cursor: `~/.cursor/mcp.json`
- Claude Code: `~/.claude.json`
- Claude Desktop: `~/Library/Application Support/Claude/claude_desktop_config.json`
- Codex: `~/.codex/config.toml`
- Antigravity: `~/.gemini/config/mcp_config.json` (plus symlinks from existing `~/.t3/userdata/providers/antigravity/*/config/mcp_config.json` profiles)

## Files

```text
servers.json                 Canonical MCP server definitions
.env.example                 Secret placeholders (real values: ~/.config/agents-config/mcp.env)
~/.local/state/agents-config/generated/  Private resolved previews (0600)
scripts/generate-mcps.py     Regenerate previews from servers.json (used by apply)
```

## Server schema

Each entry in `servers.json` supports, besides `clients`, `config`, and
per-client override blocks (`codex:`, `claude-desktop:`, ...):

```jsonc
{
  "clients": ["claude-code", "codex"],
  "platforms": ["darwin"],               // omit = every platform
  "profiles": ["mac-admin"],             // omit = the profile's default policy
  "requires": {                           // machine capabilities; any miss ⇒ out of scope
    "executables": ["node"],
    "env": ["SOME_API_KEY"],
    "paths": ["${CODE_ROOT}/Personal/tool/dist/index.js"]
  },
  "security": "what this server can read or touch",
  "setup": "how to provision a new machine for it",
  "config": { "command": "${HOME}/.local/bin/tool" }
}
```

The schema is validated on every run. Hardcoded machine paths (`/Users/...`,
`/home/...`, `/opt/homebrew/...`) are rejected — use `${HOME}` or
`${CODE_ROOT}` (the code root comes from the active profile). Out-of-scope
servers are skipped with a printed reason and their live entries left
untouched.

## Secret handling

Real values live outside this repo. A personal machine normally uses
`~/.config/agents-config/mcp.env` with mode `0600`. Accounts that deliberately
share MCP credentials may point that path at one group-owned file (for example
`/srv/credentials/agents-config/mcp.env`) with mode `0640`; each home contains
only a symlink, not another secret copy. Group write/execute and all access for
other users are rejected. `plan` never changes permissions; it warns, while
`apply` and standalone generation stop with the exact `chmod` command when the
file is unsafe.
Canonical config uses `${VAR}` placeholders; generation injects the
literal values into private user-state previews (0600) and into live
configs on apply. Apply refuses to write configs with unresolved placeholders.
On import/promote, literal secrets are reverse-substituted back into
placeholders, and all previews are masked.

## Apply

```bash
agents-config apply --only mcps    # interactive reconcile
agents-config plan --only mcps     # read-only drift report
```

To regenerate private preview files without applying:

```bash
python3 ~/Agents/Config/MCPs/scripts/generate-mcps.py --profile mac-admin
```

The active profile filters the preview by platform, permissions, and available
requirements exactly like `agents-config apply`. The command prints the output
directory. Use `--output-dir` only when a
different private location is needed; resolved previews must never be written
inside the Git checkout.

Applies back up every touched file under
`~/.local/state/agents-config/backups/<timestamp>/`.

For config files that contain non-MCP settings, such as `~/.claude.json` and
Claude Desktop's config, the apply updates only the `mcpServers` key (or the
`[mcp_servers.*]` tables in Codex's TOML) and preserves the rest of the file.
App-managed Codex servers (`node_repl`, `computer-use`, and
`openaiDeveloperDocs`) are ignored during planning and round-tripped untouched
on write.

The restricted `devbox-agent` profile explicitly allows only the read-oriented
DB, New Relic, and Jira MCP definitions. They remain out of scope until their
commands, paths, and environment variables exist. On a trusted single-user
Devbox, both Unix accounts may read one group-owned credential file; use
least-privilege, preferably read-only service credentials because either
account can exercise their granted scope.

## HindSight

Feedback integration (mac-admin, devbox-admin) uses a separate owner-only key file, never
`mcp.env` or literal resolved headers. See [setup and runtime](hindsight/README.md).
The dedicated installer also covers existing hub profiles and OpenCode.

## Nook

The `nook` server is the control server built into the Nook browser, on
`mac-admin` only. It listens on `127.0.0.1:47823` while Nook is running, and
only after developer mode and the browser control server are turned on in
Nook's Developer settings. Nook writes its bearer token to
`~/Library/Application Support/com.gstudios.nook/dev-mcp-token` (mode 0600) on
first start and reuses it; copy that value into `NOOK_MCP_TOKEN` in the private
MCP env file. The server stays out of scope until the token file and the
variable exist. Clients report it as failed whenever Nook is not running.

## Mural

The `mural` server is built into the Mural app, on `mac-admin` only. It listens
on `127.0.0.1:7327` while Mural is running and needs no token, because it
answers only programs on the same Mac. The definition stays out of scope until
`~/Applications/Mural.app` exists.

## JEV-MCP

The `jev` server exposes a generic `decide` tool on `mac-admin`.
It accepts caller-defined evidence and questions, with no
task-specific routing or execution policy. The profile includes conditional
usage guidance from `Instructions/fragments/decisions.md`.

Provision [JEV-MCP](https://github.com/satyasaibhushan/JEV-MCP) at
`${CODE_ROOT}/Personal/JEV-MCP` on each machine using Node 22+, `npm ci`, and
`npm run build`. Put a dedicated Decisions API key in `JEV_MCP_API_KEY` in the
private `~/.config/agents-config/mcp.env` file. The existing renderer maps it to
the server's `OPENAI_API_KEY`; never put the value in this repository or tool
arguments. The server remains out of scope until Node, the build, and the key
are present. Credentials and builds are provisioned separately on each machine.

Use the existing MCP and instruction apply commands after review. This definition
does not install the runtime, provision credentials, or change approval settings.
