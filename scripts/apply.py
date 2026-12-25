#!/usr/bin/env python3
"""Reconciling apply for Agent-config (AC-1..AC-3).

One verb: fetch -> plan -> reconcile -> preview -> write.

fetch      normalizes every provider's native config (MCPs + skills) into
           (item, provider, state) triples.
plan       prints the full item x provider matrix. Every cell is exactly one of:
           in sync / added / modified / missing / unlinked / untargeted / foreign.
reconcile  walks drifted items grouped by distinct version. Verbs:
             promote   this version becomes the canonical base for every provider
             keep      import into canonical (per-client override for modified)
             overwrite regenerate the provider from canonical
             skip      leave both sides, re-ask next apply
detect     secrets from ~/.config/agents-config/mcp.env (legacy MCPs/.env.local)
           are never written into servers.json --
           literal values are reverse-substituted back to ${VAR} placeholders,
           and masked in all output.
preview    recomputes every affected item row (including promote ripple onto
           providers that were in sync with the old base) before anything is
           written. Zero writes before confirm; backups always.
targeting  skills use the active profile's `skill_clients` as their default
           client set, then mirror the MCP `clients` key via Skills/skills.json:
             {"version": 1, "skills": {"<name>": {
               "clients": ["claude-code"], "profiles": ["mac-admin"]}}}
           Both fields are sparse: absent clients targets the profile's skill
           clients; absent profiles follows the active profile's skills default
           policy.
           Reconcile decisions (keep here / stop targeting / target this agent)
           rewrite the manifest on confirm.
instructions (AC-3)
           Each provider file renders as the concatenation of the active
           profile's Instructions/fragments/* plus an optional per-provider
           `extra` fragment (Instructions/instructions.yaml, version 2):
             targets:
               claude-code:
                 path: ~/.claude/CLAUDE.md
                 legacy: ~/CLAUDE.md              # old path; apply migrates it
                 extra: providers/claude-code.md  # appended after fragments
           Same verbs as MCPs. Promote maps each live diff hunk back to the
           fragment it falls in and edits that source (rippling to every
           provider that renders it); insertions on a fragment boundary prompt
           for which side, and hunks rewriting across a boundary block promote.
           `keep` diverges the provider onto a whole-file providers/<name>.md
           `source`, opting it out of fragment rendering. v1 manifests
           (default_source) still read fine. `legacy` migration writes the new
           path and backs up + removes the old one so rules never load twice.

Usage (via scripts/agents-config, which picks a Python >= 3.11):
  agents-config apply              interactive reconcile + apply
  agents-config plan               print the drift matrix and exit (read-only)
  agents-config plan --json        machine-readable plan
  agents-config apply --only mcps  limit scope (or: skills / instructions / memory)
  agents-config apply --sync       no prompts: overwrite drift that came from
                                   canonical, skip and list live edits

--home and --platform are test seams: they retarget every home-relative path
and the platform check without touching the real home. The bare --plan flag is
kept for back-compat with `apply.py --plan`.
"""

import argparse
import difflib
import hashlib
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import tomllib
from datetime import datetime
from pathlib import Path

CONFIG_ROOT = Path(__file__).resolve().parents[1]
PROFILES_PATH = CONFIG_ROOT / "profiles.yaml"
MCPS_ROOT = CONFIG_ROOT / "MCPs"
SERVERS_PATH = MCPS_ROOT / "servers.json"
SKILLS_ROOT = CONFIG_ROOT / "Skills"
CANONICAL_SKILLS = SKILLS_ROOT / "Skills"
SKILLS_MANIFEST = SKILLS_ROOT / "skills.json"
INSTRUCTIONS_ROOT = CONFIG_ROOT / "Instructions"
INSTRUCTIONS_MANIFEST = INSTRUCTIONS_ROOT / "instructions.yaml"

MCP_CLIENTS = ["cursor", "claude-code", "claude-desktop", "codex", "antigravity"]
# Claude Desktop ships for macOS only; on Linux its config path is never read,
# so apply neither plans nor writes it there.
MCP_CLIENT_PLATFORMS = {"claude-desktop": {"darwin"}}
SKILL_AGENTS = {
    "agents": ".agents/skills",
    "claude-code": ".claude/skills",
    "codex": ".codex/skills",
    "cursor": ".cursor/skills",
    "antigravity": ".gemini/config/skills",
}
# Agent-managed skills that must never be treated as drift (see Skills/README.md).
SKILL_IGNORE = {
    "codex": {"codex-primary-runtime"},
    "claude-code": {"synced"},
}
CODEX_SKILL_FRONTMATTER_KEYS = {
    "allowed-tools", "description", "license", "metadata", "name",
}
CODEX_DROPPED_SKILL_FRONTMATTER_KEYS = {"argument-hint"}
# Agent-managed MCP servers (installed by the app itself, not by us).
MCP_IGNORE = {
    "codex": {"node_repl", "computer-use", "openaiDeveloperDocs"},
}

IN_SYNC = "in sync"
ADDED = "added"
MODIFIED = "modified"
MISSING = "missing"
UNLINKED = "unlinked"
UNTARGETED = "untargeted"  # in canonical, provider not targeted, but present live
ORPHANED = "orphaned"      # canonical skill removed, provider link still present
FOREIGN = "foreign"        # symlink pointing somewhere non-canonical
MIGRATE = "migrate"        # content in sync, but a legacy path still loads
DRIFT_STATES = {ADDED, MODIFIED, MISSING, UNLINKED, UNTARGETED, ORPHANED, MIGRATE}


def load_genmod():
    """Reuse generate-mcps.py's substitution + per-client transform logic so
    desired state here can never diverge from what generation produces."""
    spec = importlib.util.spec_from_file_location(
        "genmcps", MCPS_ROOT / "scripts" / "generate-mcps.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def mcp_config_paths(home, platform=None):
    paths = {
        "cursor": home / ".cursor/mcp.json",
        "claude-code": home / ".claude.json",
        "claude-desktop": home / "Library/Application Support/Claude/claude_desktop_config.json",
        "codex": home / ".codex/config.toml",
        "antigravity": home / ".gemini/config/mcp_config.json",
    }
    if platform is None:
        return paths
    return {client: path for client, path in paths.items()
            if platform in MCP_CLIENT_PLATFORMS.get(client, {platform})}


# ---------------------------------------------------------------- secrets

def build_secret_map(env):
    """value -> ${VAR}, for masking output and reverse-substituting imports.
    Longest values first so ${CODE_ROOT} wins over its ${HOME} prefix."""
    return {
        value: "${%s}" % name
        for name, value in sorted(env.items(), key=lambda kv: -len(kv[1]))
        if value and len(value) >= 6
    }


def reverse_substitute(value, secret_map):
    if isinstance(value, str):
        for secret, placeholder in secret_map.items():
            if secret in value:
                value = value.replace(secret, placeholder)
        return value
    if isinstance(value, list):
        return [reverse_substitute(item, secret_map) for item in value]
    if isinstance(value, dict):
        return {k: reverse_substitute(v, secret_map) for k, v in value.items()}
    return value


def render(value, secret_map, indent=None):
    return json.dumps(reverse_substitute(value, secret_map), indent=indent, sort_keys=True)


# ---------------------------------------------------------------- fetch: MCPs

def read_live_mcps(client, path):
    if not path.exists():
        return {}
    try:
        raw = path.read_text()
        if not raw.strip():
            return {}
        if client == "codex":
            return tomllib.loads(raw).get("mcp_servers", {}) or {}
        data = json.loads(raw)
        return data.get("mcpServers", {}) or {}
    except Exception as exc:  # unreadable config is a hard stop, not silent drift
        sys.exit(f"error: cannot parse {path}: {exc}")


def desired_mcp(genmod, name, entry, client, env):
    """What generation would produce for this (server, client), or None."""
    if client not in entry.get("clients", []):
        return None
    if client == "codex":
        config = genmod.codex_server_config(entry, env)
        if not config.get("env"):
            config.pop("env", None)  # TOML generation omits empty env tables
        return config
    generated = genmod.json_config_for_client({name: entry}, client, env)
    return generated["mcpServers"].get(name)


def plan_header_files(genmod, servers, env):
    """-> {path: content} for mcp-remote --header-file files that differ on
    disk. A header file keeps the credential out of argv, where any process
    listing shows it; the key itself still lives only in mcp.env."""
    drift = {}
    for entry in servers.values():
        for raw_path, headers in entry.get("header_files", {}).items():
            path = Path(genmod.substitute(raw_path, env))
            content = "".join(f"{name}: {genmod.substitute(value, env)}\n"
                              for name, value in sorted(headers.items()))
            if not path.exists() or path.read_text() != content:
                drift[path] = content
    return drift


def write_header_files(drift, home, stamp):
    for path, content in drift.items():
        backup(path, home, stamp)
        private_mkdir(path.parent)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(content)
        os.chmod(path, 0o600)


def t3_antigravity_profile_config_dirs(home):
    """Return existing T3 Code Antigravity profile config directories.
    T3 runs each Antigravity instance with an isolated GEMINI_HOME and links
    global skills and rules from ~/.gemini, but leaves mcp_config.json isolated.
    Only existing profiles are enrolled; never create T3 directories."""
    root = home / ".t3" / "userdata" / "providers" / "antigravity"
    if not root.is_dir():
        return []
    dirs = []
    for entry in sorted(root.iterdir()):
        config = entry / "config"
        if entry.is_dir() and not entry.is_symlink() and config.is_dir():
            dirs.append(config)
    return dirs


def plan_antigravity_t3_mcp_links(home, enabled=True):
    """-> (links, conflicts) for existing T3 Antigravity profile mcp_config.json
    files that should symlink to ~/.gemini/config/mcp_config.json."""
    if not enabled:
        return [], []
    canonical = mcp_config_paths(home)["antigravity"]
    canonical_resolved = canonical.resolve()
    canonical_servers = read_live_mcps("antigravity", canonical) if canonical.exists() else None
    links, conflicts = [], []
    for config_dir_path in t3_antigravity_profile_config_dirs(home):
        link = config_dir_path / "mcp_config.json"
        if link.is_symlink():
            raw = link.readlink()
            dest = (raw if raw.is_absolute() else link.parent / raw).resolve()
            if dest == canonical_resolved:
                continue
            conflicts.append((link, f"symlink points elsewhere ({dest})"))
        elif link.exists():
            if not link.is_file():
                conflicts.append((link, "not a regular file"))
                continue
            raw = link.read_text().strip()
            if not raw:
                links.append(link)
                continue
            try:
                data = json.loads(raw)
            except Exception:
                conflicts.append((link, "unparseable JSON; left alone"))
                continue
            if (isinstance(data, dict) and set(data) <= {"mcpServers"}
                    and not (data.get("mcpServers") or {})):
                links.append(link)
            elif (isinstance(data, dict) and canonical_servers is not None
                    and norm(data.get("mcpServers") or {}) == norm(canonical_servers)):
                links.append(link)
            else:
                conflicts.append((link, "has custom MCP config; left alone"))
        else:
            links.append(link)
    return links, conflicts


def write_antigravity_t3_mcp_links(links, home, stamp):
    canonical = mcp_config_paths(home)["antigravity"]
    if not links or not canonical.exists():
        return []
    linked = []
    for link in links:
        backup(link, home, stamp)
        if link.exists() or link.is_symlink():
            link.unlink()
        link.symlink_to(canonical)
        linked.append(link)
    return linked


def norm(value):
    return json.dumps(value, sort_keys=True)


# ---------------------------------------------------------------- MCP scope

SERVER_KEYS = {"clients", "config", "header_files", "platforms", "profiles",
               "requires", "security", "setup"}
REQUIRES_KEYS = {"executables", "env", "paths"}
HARDCODED_PATHS = ("/Users/", "/home/", "/opt/homebrew")


def path_vars(env, home, profile):
    """Overlay ${HOME}/${CODE_ROOT} onto the secrets env. They ride the same
    substitution pipeline forward (rendering) and the same reverse map back
    (promote writes ${HOME}, never a literal /Users/... path)."""
    env = dict(env)
    env["HOME"] = str(home)
    code_root = profile.get("code_root", "~/Code")
    env["CODE_ROOT"] = str(home / code_root[2:]) \
        if code_root.startswith("~/") else code_root
    return env


def validate_servers(servers, profiles):
    """Hard stop on schema violations: a bad servers.json must never
    half-apply on some machine and silently no-op on another."""
    errors = []
    allowed = SERVER_KEYS | set(MCP_CLIENTS)
    for name, entry in servers.items():
        errors += [f"{name}: unknown key {key!r}" for key in entry
                   if key not in allowed]
        errors += [f"{name}: unknown client {c!r}"
                   for c in entry.get("clients", []) if c not in MCP_CLIENTS]
        errors += [f"{name}: unknown platform {p!r}"
                   for p in entry.get("platforms", [])
                   if p not in ("darwin", "linux")]
        errors += [f"{name}: unknown profile {p!r}"
                   for p in entry.get("profiles", []) if p not in profiles]
        errors += [f"{name}: requires: unknown key {key!r}"
                   for key in entry.get("requires", {})
                   if key not in REQUIRES_KEYS]
        blob = json.dumps([entry.get("config"), entry.get("header_files"),
                           *(entry.get(c) for c in MCP_CLIENTS)])
        errors += [f"{name}: hardcoded path ({prefix}...) — use "
                   "${HOME} or ${CODE_ROOT}"
                   for prefix in HARDCODED_PATHS if prefix in blob]
    if errors:
        sys.exit("error: MCPs/servers.json failed validation:\n  "
                 + "\n  ".join(errors))


def partition_servers(genmod, servers, profile, platform, env):
    """-> (in_scope, out_of_scope {name: reason}). Out-of-scope servers are
    invisible to plan and apply: their live entries are left exactly as found,
    never flagged as strays, never regenerated."""
    in_scope, out = {}, {}
    for name, entry in servers.items():
        platforms = entry.get("platforms")
        allowed_profiles = entry.get("profiles")
        if platforms and platform not in platforms:
            out[name] = f"not for {platform} (platforms: {', '.join(platforms)})"
        elif allowed_profiles is not None and profile["name"] not in allowed_profiles:
            out[name] = f"not enabled for profile {profile['name']}"
        elif allowed_profiles is None and profile.get("mcps") == "default-deny":
            out[name] = f"profile {profile['name']} denies MCPs by default"
        else:
            requires = entry.get("requires", {})
            missing = [f"executable {exe!r}"
                       for exe in requires.get("executables", [])
                       if not shutil.which(exe)]
            missing += [f"env var {var}" for var in requires.get("env", [])
                        if not (env.get(var) or os.environ.get(var))]
            missing += [f"path {p}" for p in requires.get("paths", [])
                        if not Path(genmod.substitute(p, env)).exists()]
            if missing:
                out[name] = "missing " + ", ".join(missing)
            else:
                in_scope[name] = entry
    return in_scope, out


def plan_mcps(genmod, servers, env, home, ignore=frozenset(), platform=None):
    """-> {name: {client: cell}} where cell = {state, live, desired}.
    live_all holds only the clients available on platform (all when None)."""
    paths = mcp_config_paths(home, platform)
    live_all = {client: read_live_mcps(client, path) for client, path in paths.items()}

    items = {}
    names = set(servers)
    for live in live_all.values():
        names |= set(live)
    names -= set(ignore)

    for name in sorted(names, key=str.lower):
        entry = servers.get(name)
        cells = {}
        for client in live_all:
            if name in MCP_IGNORE.get(client, set()):
                continue  # app-managed; write-back still round-trips it untouched
            live = live_all[client].get(name)
            desired = desired_mcp(genmod, name, entry, client, env) if entry else None
            if live is None and desired is None:
                continue
            if desired is None and live is not None:
                state = ADDED if entry is None else UNTARGETED
            elif live is None:
                state = MISSING
            elif norm(live) == norm(desired):
                state = IN_SYNC
            else:
                state = MODIFIED
            cells[client] = {"state": state, "live": live, "desired": desired}
        if cells:
            items[name] = cells
    return items, live_all


# ---------------------------------------------------------------- fetch: skills

def load_skill_targets(profiles):
    """Skills/skills.json -> {name: {clients?, profiles?}}.

    Both keys are sparse. An absent clients key targets the active profile's
    skill clients; an absent profiles key follows the active profile's skills
    default policy.
    """
    if not SKILLS_MANIFEST.exists():
        return {}
    try:
        data = json.loads(SKILLS_MANIFEST.read_text())
    except Exception as exc:
        sys.exit(f"error: cannot parse {SKILLS_MANIFEST}: {exc}")
    targets = {}
    for name, entry in (data.get("skills") or {}).items():
        if not isinstance(entry, dict):
            sys.exit(f"error: skills.json: {name}: entry must be an object")
        unknown_keys = set(entry) - {"clients", "profiles"}
        if unknown_keys:
            sys.exit(f"error: skills.json: {name}: unknown key(s): "
                     + ", ".join(sorted(unknown_keys)))
        clients = entry.get("clients", list(SKILL_AGENTS))
        allowed_profiles = entry.get("profiles")
        if not isinstance(clients, list):
            sys.exit(f"error: skills.json: {name}: clients must be a list")
        if allowed_profiles is not None and not isinstance(allowed_profiles, list):
            sys.exit(f"error: skills.json: {name}: profiles must be a list")
        unknown = [c for c in clients if c not in SKILL_AGENTS]
        if unknown:
            sys.exit(f"error: skills.json: {name}: unknown client(s): {', '.join(unknown)}")
        unknown_profiles = [p for p in (allowed_profiles or []) if p not in profiles]
        if unknown_profiles:
            sys.exit(f"error: skills.json: {name}: unknown profile(s): "
                     + ", ".join(unknown_profiles))
        targets[name] = dict(entry)
    return targets


def configured_skill_clients(name, targets):
    return targets.get(name, {}).get("clients", list(SKILL_AGENTS))


def skill_clients(name, targets, profile):
    entry = targets.get(name, {})
    allowed_profiles = entry.get("profiles")
    if allowed_profiles is not None:
        enabled = profile["name"] in allowed_profiles
    else:
        enabled = profile.get("skills", "default-allow") == "default-allow"
    if not enabled:
        return []
    profile_clients = profile.get("skill_clients", list(SKILL_AGENTS))
    target_clients = configured_skill_clients(name, targets)
    return [agent for agent in SKILL_AGENTS
            if agent in profile_clients and agent in target_clients]


def write_skill_targets(targets):
    manifest = {
        "version": 1,
        "skills": {
            name: entry
            for name, entry in sorted(targets.items(), key=lambda kv: kv[0].lower())
        },
    }
    SKILLS_MANIFEST.write_text(json.dumps(manifest, indent=2) + "\n")


def dir_digest(path, overrides=None):
    overrides = overrides or {}
    digest = hashlib.sha256()
    files = {
        file.relative_to(path): file
        for file in Path(path).rglob("*")
        if file.is_file() and file.name != ".DS_Store"
    }
    for relpath in sorted(set(files) | set(overrides), key=str):
        file = files.get(relpath)
        digest.update(str(relpath).encode())
        digest.update(overrides.get(relpath, file.read_bytes() if file else b""))
    return digest.hexdigest()


def codex_skill_overrides(canonical_path):
    """Return Codex-only file content without changing the canonical skill.

    Cursor's disable-model-invocation frontmatter has the same meaning as
    Codex's agents/openai.yaml policy.allow_implicit_invocation setting.
    """
    skill_path = canonical_path / "SKILL.md"
    if not skill_path.is_file():
        return {}

    lines = skill_path.read_text().splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        return {}
    frontmatter_end = next(
        (index for index, line in enumerate(lines[1:], 1) if line.strip() == "---"),
        None,
    )
    if frontmatter_end is None:
        return {}

    explicit_only = False
    transformed = []
    for index, line in enumerate(lines):
        if 0 < index < frontmatter_end and not line[:1].isspace():
            key, separator, raw_value = line.partition(":")
            if separator and key == "disable-model-invocation":
                value = raw_value.split(" #", 1)[0].strip().strip("'\"").lower()
                if value not in {"true", "false"}:
                    sys.exit(
                        f"error: {skill_path}: disable-model-invocation must be true or false"
                    )
                explicit_only = value == "true"
                continue
            if separator and key in CODEX_DROPPED_SKILL_FRONTMATTER_KEYS:
                continue
            if separator and key not in CODEX_SKILL_FRONTMATTER_KEYS:
                sys.exit(f"error: {skill_path}: no Codex transform for frontmatter key {key}")
        transformed.append(line)

    overrides = {Path("SKILL.md"): "".join(transformed).encode()}
    if explicit_only:
        openai_rel = Path("agents/openai.yaml")
        openai_path = canonical_path / openai_rel
        existing = openai_path.read_text() if openai_path.is_file() else ""
        overrides[openai_rel] = codex_disable_implicit_invocation(existing).encode()
    return overrides


def codex_disable_implicit_invocation(content):
    lines = content.splitlines(keepends=True)
    policy_start = None
    policy_end = len(lines)
    for index, line in enumerate(lines):
        stripped = line.strip()
        if line == line.lstrip() and stripped:
            key, separator, raw_value = stripped.partition(":")
            if separator and key == "policy":
                value = raw_value.split(" #", 1)[0].strip()
                if value == "{}":
                    lines[index] = "policy:\n"
                elif value:
                    sys.exit("error: agents/openai.yaml: inline policy must be empty")
                policy_start = index
                continue
        if (policy_start is not None and index > policy_start
                and line == line.lstrip() and stripped and not stripped.startswith("#")):
            policy_end = index
            break

    if policy_start is None:
        if content and not content.endswith("\n"):
            content += "\n"
        if content:
            content += "\n"
        return content + "policy:\n  allow_implicit_invocation: false\n"

    direct_indents = [
        len(line) - len(line.lstrip())
        for line in lines[policy_start + 1:policy_end]
        if line.strip() and not line.lstrip().startswith("#")
    ]
    direct_indent = min(direct_indents, default=2)
    for index in range(policy_start + 1, policy_end):
        indent_size = len(lines[index]) - len(lines[index].lstrip())
        if (indent_size == direct_indent
                and lines[index].lstrip().startswith("allow_implicit_invocation:")):
            indent = lines[index][:indent_size]
            lines[index] = f"{indent}allow_implicit_invocation: false\n"
            return "".join(lines)

    lines.insert(policy_start + 1, "  allow_implicit_invocation: false\n")
    return "".join(lines)


def codex_skill_digest(canonical_path):
    return dir_digest(canonical_path, codex_skill_overrides(canonical_path))


def detach_staged_override_path(staged_root, canonical_root, relpath):
    staged_parent = staged_root
    canonical_parent = canonical_root
    for part in relpath.parent.parts:
        staged_parent /= part
        canonical_parent /= part
        if staged_parent.is_symlink():
            staged_parent.unlink()
            shutil.copytree(
                canonical_parent,
                staged_parent,
                symlinks=True,
                ignore=shutil.ignore_patterns(".DS_Store"),
            )
    path = staged_root / relpath
    if path.is_symlink():
        path.unlink()
    return path


def write_codex_skill_view(canonical_path, generated_path, home, stamp):
    overrides = codex_skill_overrides(canonical_path)
    expected_digest = dir_digest(canonical_path, overrides)
    if generated_path.is_dir() and dir_digest(generated_path) == expected_digest:
        return False

    private_mkdir(generated_path.parent)
    with tempfile.TemporaryDirectory(dir=generated_path.parent) as tmp:
        staged = Path(tmp) / generated_path.name
        shutil.copytree(
            canonical_path,
            staged,
            symlinks=True,
            ignore=shutil.ignore_patterns(".DS_Store"),
        )
        for relpath, content in overrides.items():
            path = detach_staged_override_path(staged, canonical_path, relpath)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        if generated_path.exists() or generated_path.is_symlink():
            backup(generated_path, home, stamp)
            if generated_path.is_dir() and not generated_path.is_symlink():
                shutil.rmtree(generated_path)
            else:
                generated_path.unlink()
        staged.replace(generated_path)
    return True


def plan_skills(home, targets, profile):
    """-> {name: {agent: cell}} with skill states per agent directory.
    Profile and client scope mirror MCP policy; out-of-scope skills are left
    exactly as found and omitted from the plan."""
    canonical = {
        p.name: p for p in sorted(CANONICAL_SKILLS.iterdir())
        if p.is_dir() and not p.name.startswith(".")
    } if CANONICAL_SKILLS.is_dir() else {}

    items = {}
    for agent, rel in SKILL_AGENTS.items():
        agent_dir = home / rel
        profile_clients = profile.get("skill_clients", list(SKILL_AGENTS))
        ignore = SKILL_IGNORE.get(agent, set())
        seen = set()
        if agent_dir.is_dir():
            for target in sorted(agent_dir.iterdir()):
                name = target.name
                if name.startswith(".") or name in ignore:
                    continue
                if agent not in profile_clients and name not in canonical:
                    continue  # excluded roots do not import unrelated live skills
                seen.add(name)
                if name in canonical and not skill_clients(name, targets, profile):
                    continue  # out of scope: leave the live entry untouched
                cell = classify_skill(target, canonical.get(name), agent, home)
                if cell is None:
                    continue
                if (name in canonical and cell["state"] != FOREIGN
                        and agent not in skill_clients(name, targets, profile)):
                    # in canonical, present live, but this agent isn't targeted
                    profile_clients = profile.get(
                        "skill_clients", list(SKILL_AGENTS))
                    cell = {
                        "state": UNTARGETED,
                        "kind": "dir" if cell["state"] == UNLINKED else "link",
                        "identical": cell.get("identical", True),
                        "path": str(target),
                        "profile_excluded": agent not in profile_clients,
                    }
                items.setdefault(name, {})[agent] = cell
        for name in canonical:
            if name not in seen and agent in skill_clients(name, targets, profile):
                items.setdefault(name, {})[agent] = {"state": MISSING}

    # drop rows where every agent is in sync
    return {
        name: cells for name, cells in sorted(items.items(), key=lambda kv: kv[0].lower())
        if any(cell["state"] != IN_SYNC for cell in cells.values())
    }, canonical


def classify_skill(target, canonical_path, agent=None, home=None):
    if target.is_symlink():
        link = target.readlink()
        dest = link if link.is_absolute() else target.parent / link
        dest = dest.resolve()
        if canonical_path:
            if agent == "codex":
                generated = codex_generated_skills_dir(home) / canonical_path.name
                if dest == generated.resolve():
                    if (generated.is_dir()
                            and dir_digest(generated) == codex_skill_digest(canonical_path)):
                        return {"state": IN_SYNC}
                    return {"state": MODIFIED, "path": str(target)}
                if dest == canonical_path.resolve():
                    return {"state": MIGRATE, "path": str(target)}
            elif dest == canonical_path.resolve():
                return {"state": IN_SYNC}
        if not canonical_path and dest.parent == CANONICAL_SKILLS.resolve():
            return {"state": ORPHANED, "dest": str(dest), "path": str(target)}
        if (not canonical_path and agent == "codex" and home is not None
                and dest.parent == codex_generated_skills_dir(home).resolve()):
            return {"state": ORPHANED, "dest": str(dest), "path": str(target)}
        return {"state": FOREIGN, "dest": str(dest)}
    if target.is_dir():
        if canonical_path:
            desired_digest = (codex_skill_digest(canonical_path)
                              if agent == "codex" else dir_digest(canonical_path))
            identical = dir_digest(target) == desired_digest
            return {"state": UNLINKED, "identical": identical, "path": str(target)}
        return {"state": ADDED, "path": str(target), "digest": dir_digest(target)}
    return None  # stray file; not a skill


# ---------------------------------------------------------------- fetch: instructions

def load_yaml_subset(text, origin="yaml"):
    """Minimal YAML: nested mappings of scalar strings and inline [a, b] lists,
    plus comments. That is all our manifests need, and it keeps the repo
    dependency-free."""
    root = {}
    stack = [(-1, root)]
    for raw in text.splitlines():
        line = raw.split(" #", 1)[0].rstrip()
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        indent = len(line) - len(line.lstrip())
        key, sep, value = line.strip().partition(":")
        if not sep:
            sys.exit(f"error: {origin}: cannot parse line: {raw!r}")
        value = value.strip()
        while stack and indent <= stack[-1][0]:
            stack.pop()
        parent = stack[-1][1]
        if value == "":
            parent[key] = {}
            stack.append((indent, parent[key]))
        elif value.startswith("[") and value.endswith("]"):
            inner = value[1:-1].strip()
            parent[key] = [item.strip().strip("'\"")
                           for item in inner.split(",")] if inner else []
        else:
            parent[key] = value.strip("'\"")
    return root


# ---------------------------------------------------------------- profiles

POLICY_VALUES = ("default-allow", "default-deny")


def config_dir(home):
    return home / ".config" / "agents-config"


def state_dir(home):
    return home / ".local" / "state" / "agents-config"


def codex_generated_skills_dir(home):
    return state_dir(home) / "generated" / "codex" / "skills"


def load_local_config(home):
    path = config_dir(home) / "config.json"
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text())
    except Exception as exc:
        sys.exit(f"error: cannot parse {path}: {exc}")


def private_mkdir(path):
    """mkdir -p with 0700 on every directory we create (never loosens existing)."""
    missing = []
    probe = path
    while not probe.exists():
        missing.append(probe)
        probe = probe.parent
    path.mkdir(parents=True, exist_ok=True)
    for created in missing:
        os.chmod(created, 0o700)


def save_local_config(home, updates):
    path = config_dir(home) / "config.json"
    data = load_local_config(home)
    data.update(updates)
    private_mkdir(path.parent)
    path.write_text(json.dumps(data, indent=2) + "\n")
    os.chmod(path, 0o600)


def load_profiles():
    if not PROFILES_PATH.exists():
        sys.exit(f"error: {PROFILES_PATH} not found")
    data = load_yaml_subset(PROFILES_PATH.read_text(), origin="profiles.yaml")
    return data.get("profiles") or {}


def resolve_profile(args, profiles):
    name = args.profile or load_local_config(args.home).get("profile")
    available = ", ".join(sorted(profiles)) or "none defined"
    if not name:
        sys.exit("error: no profile selected. Pass --profile <name> "
                 f"(available: {available}); apply saves the choice "
                 "in ~/.config/agents-config/config.json for later runs.")
    if name not in profiles:
        sys.exit(f"error: unknown profile {name!r} (available: {available})")
    profile = dict(profiles[name])
    profile["name"] = name
    if profile.get("platform") not in ("darwin", "linux"):
        sys.exit(f"error: profiles.yaml: {name}: platform must be darwin or linux")
    if profile["platform"] != args.platform:
        sys.exit(f"error: profile {name!r} is for {profile['platform']}, "
                 f"but this host is {args.platform}")
    if profile.get("mode", "read-write") not in ("read-write", "read-only"):
        sys.exit(f"error: profiles.yaml: {name}: mode must be read-write or read-only")
    for policy in ("mcps", "skills"):
        if profile.get(policy, "default-allow") not in POLICY_VALUES:
            sys.exit(f"error: profiles.yaml: {name}: {policy} must be one of: "
                     + ", ".join(POLICY_VALUES))
    if not isinstance(profile.get("skill_clients", list(SKILL_AGENTS)), list):
        sys.exit(f"error: profiles.yaml: {name}: skill_clients must be a [list]")
    unknown_skill_clients = [
        client for client in profile.get("skill_clients", list(SKILL_AGENTS))
        if client not in SKILL_AGENTS
    ]
    if unknown_skill_clients:
        sys.exit(f"error: profiles.yaml: {name}: unknown skill client(s): "
                 + ", ".join(unknown_skill_clients))
    if not isinstance(profile.get("fragments", []), list):
        sys.exit(f"error: profiles.yaml: {name}: fragments must be a [list]")
    return profile


def run_preflight(profile):
    for check in profile.get("preflight", []):
        if check == "not-root":
            if os.geteuid() == 0:
                sys.exit(f"error: preflight {check}: refusing to run as root")
        elif check == "no-privileged-groups":
            import grp
            names = set()
            for gid in os.getgroups():
                try:
                    names.add(grp.getgrgid(gid).gr_name)
                except KeyError:
                    pass
            privileged = names & {"root", "sudo", "wheel", "admin"}
            if privileged:
                sys.exit(f"error: preflight {check}: account belongs to "
                         f"privileged group(s): {', '.join(sorted(privileged))}")
        else:
            sys.exit(f"error: profiles.yaml: unknown preflight check {check!r}")


def effective_mode(profile):
    """Profile mode, downgraded to read-only when the checkout is not ours to
    write. Read-only may sync canonical -> home but never promote/import."""
    mode = profile.get("mode", "read-write")
    if mode == "read-write" and not os.access(CONFIG_ROOT, os.W_OK):
        print("note: checkout is not writable; running in read-only mode",
              file=sys.stderr)
        mode = "read-only"
    return mode


def load_instruction_targets():
    """-> (targets, default_source). v2 manifests return default_source=None;
    entries may carry source/extra/legacy. v1 manifests (default_source set)
    keep the old whole-file rendering for every entry."""
    if not INSTRUCTIONS_MANIFEST.exists():
        return {}, None
    data = load_yaml_subset(INSTRUCTIONS_MANIFEST.read_text(),
                            origin="instructions.yaml")
    v1 = "default_source" in data or data.get("version") == "1"
    default_source = data.get("default_source", "AGENTS.md") if v1 else None
    targets = {}
    for provider, entry in (data.get("targets") or {}).items():
        if not isinstance(entry, dict) or "path" not in entry:
            sys.exit(f"error: instructions.yaml: {provider}: needs a path")
        target = {"path": entry["path"]}
        if v1:
            target["source"] = entry.get("source", default_source)
        else:
            for key in ("source", "extra", "legacy"):
                if key in entry:
                    target[key] = entry[key]
        targets[provider] = target
    return targets, default_source


def write_instruction_targets(targets):
    lines = [
        "# Which instructions file belongs to which provider.",
        "# Rendering: active profile fragments + optional per-provider `extra`;",
        "# an explicit `source` opts the provider out of fragment rendering.",
        "# `legacy` is an old live path that apply migrates to `path`.",
        "# NOTE: hand-written comments below this header are lost when apply",
        "# rewrites this file.",
        "version: 2",
        "targets:",
    ]
    for provider in sorted(targets, key=str.lower):
        entry = targets[provider]
        lines.append(f"  {provider}:")
        lines.append(f"    path: {entry['path']}")
        for key in ("legacy", "extra", "source"):
            if entry.get(key):
                lines.append(f"    {key}: {entry[key]}")
    INSTRUCTIONS_MANIFEST.write_text("\n".join(lines) + "\n")


def instruction_path(path_str, home):
    return home / path_str[2:] if path_str.startswith("~/") else Path(path_str)


def instruction_sources(entry, profile, default_source):
    """-> ordered source relpaths (under Instructions/) whose concatenation
    renders this provider. A diverged provider has exactly one."""
    if entry.get("source"):
        return [entry["source"]]
    if default_source:  # v1 manifest
        return [default_source]
    sources = [f"fragments/{name}" for name in profile.get("fragments", [])]
    if entry.get("extra"):
        sources.append(entry["extra"])
    if not sources:
        sys.exit(f"error: profile {profile.get('name')!r} renders no "
                 "instruction fragments")
    return sources


def render_instruction(relpaths, overrides=None):
    """-> (text, spans). Fragments are joined by exactly one blank separator
    line, so rendering is a pure concatenation: every rendered line maps back
    to one source file, and spans (start, end, relpath) record the mapping."""
    parts = []
    for relpath in relpaths:
        if overrides is not None and relpath in overrides:
            content = overrides[relpath]
        else:
            path = INSTRUCTIONS_ROOT / relpath
            if not path.exists():
                sys.exit(f"error: instructions source Instructions/{relpath} "
                         "does not exist")
            content = path.read_text()
        parts.append(content.rstrip("\n"))
    spans = []
    line = 0
    for relpath, part in zip(relpaths, parts):
        count = part.count("\n") + 1
        spans.append((line, line + count, relpath))
        line += count + 1  # the separator blank line
    return "\n\n".join(parts) + "\n", spans


def plan_instructions(targets, home, profile, default_source):
    """-> {provider: cell}. live = what reconcile diffs against (the legacy
    file's content when only it exists); target_live = content at the real
    target path. MIGRATE = content is right but the legacy file still loads."""
    items = {}
    for provider, entry in targets.items():
        relpaths = instruction_sources(entry, profile, default_source)
        desired, spans = render_instruction(relpaths)
        path = instruction_path(entry["path"], home)
        target_live = path.read_text() if path.exists() else None
        legacy = instruction_path(entry["legacy"], home) if entry.get("legacy") else None
        legacy_live = legacy.read_text() if legacy and legacy.exists() else None

        live = target_live if target_live is not None else legacy_live
        if live is None:
            state = MISSING
        elif live != desired:
            state = MODIFIED
        elif legacy_live is not None:
            state = MIGRATE
        else:
            state = IN_SYNC
        items[provider] = {
            "state": state, "live": live, "desired": desired, "path": path,
            "target_live": target_live,
            "legacy": legacy if legacy_live is not None else None,
            "spans": spans, "sources": relpaths,
            "source": relpaths[0] if len(relpaths) == 1 else "fragments",
        }
    return items


def print_instructions_plan(items):
    drifted = {p: c for p, c in items.items() if c["state"] != IN_SYNC}
    print(f"\nINSTRUCTIONS DRIFT PLAN — {len(drifted)} file(s) need attention")
    if not drifted:
        return drifted
    width = max(len(p) for p in drifted) + 2
    pwidth = max(len(str(c["path"])) for c in drifted.values()) + 2
    for provider, cell in drifted.items():
        print("  " + provider.ljust(width) + str(cell["path"]).ljust(pwidth)
              + STATE_MARK[cell["state"]])
    return drifted


def map_hunks_to_sources(old_lines, live_lines, spans):
    """-> (edits, boundary_inserts, blocked).
    edits: {relpath: [(lo, hi, replacement_lines)]} in source-local coords —
      hunks that fall entirely within one fragment promote automatically.
    boundary_inserts: [(prev_relpath, next_relpath, lines)] pure insertions
      between fragments — the caller asks which side they belong to.
    blocked: hunks rewriting lines across a fragment boundary — promote is
      unavailable for the whole edit when any exist."""
    edits, boundary, blocked = {}, [], []
    matcher = difflib.SequenceMatcher(a=old_lines, b=live_lines, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        repl = live_lines[j1:j2]
        if i1 == i2:  # pure insertion at old-render position i1
            inside = next(((s, e, rel) for s, e, rel in spans if s < i1 < e), None)
            if inside:
                edits.setdefault(inside[2], []).append(
                    (i1 - inside[0], i1 - inside[0], repl))
            else:
                prev = next((rel for s, e, rel in reversed(spans) if e <= i1), None)
                nxt = next((rel for s, e, rel in spans if s >= i1), None)
                boundary.append((prev, nxt, repl))
            continue
        span = next(((s, e, rel) for s, e, rel in spans if s <= i1 and i2 <= e), None)
        if span:
            edits.setdefault(span[2], []).append((i1 - span[0], i2 - span[0], repl))
        else:
            blocked.append((i1, i2, repl))
    return edits, boundary, blocked


def apply_source_edits(relpath, source_edits, overrides):
    """Apply source-local line edits on top of any pending override content."""
    base = overrides.get(relpath)
    if base is None:
        base = (INSTRUCTIONS_ROOT / relpath).read_text()
    lines = base.rstrip("\n").split("\n")
    for lo, hi, repl in sorted(source_edits, reverse=True):
        lines[lo:hi] = repl
    overrides[relpath] = "\n".join(lines) + "\n"


def reconcile_instructions(items, targets, secret_map, read_only=False):
    """-> (new_targets, source_updates, resolutions, skipped).
    source_updates: {relpath under Instructions/: new content}. A provider
    resolved \'sync\' gets rewritten at its target path; a live legacy file is
    backed up and removed in the same apply (see final_instructions)."""
    new_targets = {p: dict(e) for p, e in targets.items()}
    source_updates = {}
    resolutions = {}
    skipped = []

    drifted = {p: c for p, c in items.items() if c["state"] != IN_SYNC}
    groups = {}  # identical live edits over the same sources -> one decision
    for provider, cell in drifted.items():
        if cell["state"] == MODIFIED:
            groups.setdefault((tuple(cell["sources"]), cell["live"]), []).append(provider)
    total = len(groups) + sum(
        1 for c in drifted.values() if c["state"] in (MISSING, MIGRATE))
    index = 0

    for (sources, live), providers in groups.items():
        index += 1
        cell = items[providers[0]]
        label = ", ".join(f"Instructions/{s}" for s in sources)
        print(f"\n[{index}/{total}] instructions — modified in {', '.join(providers)} "
              f"(rendered from: {label})")
        old_lines = cell["desired"].splitlines()
        live_lines = live.splitlines()
        diff = list(difflib.unified_diff(
            old_lines, live_lines,
            fromfile="canonical render", tofile="live", lineterm=""))
        for line in diff[:80]:
            print("    " + reverse_substitute(line, secret_map))
        if len(diff) > 80:
            print(f"    ... ({len(diff) - 80} more diff lines)")

        edits, boundary, blocked = map_hunks_to_sources(
            old_lines, live_lines, cell["spans"])
        choices = {
            "p": "promote — fold the live edits back into the source file(s) "
                 "(ripples to every provider rendering them)",
            "k": "keep — diverge: store the whole live file as a per-provider source",
            "o": "overwrite — regenerate from canonical",
            "s": "skip",
        }
        if blocked:
            choices.pop("p")
            print("    (promote unavailable: an edit rewrites lines across a "
                  "fragment boundary — split the edit or diverge)")
        choice = ask("", filter_choices(choices, read_only))
        if choice == "p":
            for prev, nxt, repl in boundary:
                print("    inserted lines sit on the boundary between two fragments:")
                for line in repl[:10]:
                    print("      + " + reverse_substitute(line, secret_map))
                options = {}
                if prev:
                    options["a"] = f"append to Instructions/{prev}"
                if nxt:
                    options["b"] = f"prepend to Instructions/{nxt}"
                options["s"] = "skip this inserted block"
                picked = ask("", options)
                if picked == "a":
                    edits.setdefault(prev, []).append((sys.maxsize, sys.maxsize, repl))
                elif picked == "b":
                    edits.setdefault(nxt, []).append((0, 0, repl))
            for relpath, source_edits in edits.items():
                apply_source_edits(relpath, source_edits, source_updates)
            resolutions.update({p: "sync" for p in providers})
        elif choice == "k":
            for provider in providers:
                relpath = f"providers/{provider}.md"
                source_updates[relpath] = live
                new_targets[provider]["source"] = relpath
                new_targets[provider].pop("extra", None)
                resolutions[provider] = "sync"
        elif choice == "o":
            resolutions.update({p: "sync" for p in providers})
        else:
            skipped.append(("instructions", providers, MODIFIED))

    for provider, cell in drifted.items():
        if cell["state"] == MISSING:
            index += 1
            print(f"\n[{index}/{total}] instructions — missing in {provider} "
                  f"({cell['path']})")
            choice = ask("", filter_choices({
                "o": "overwrite — write it from canonical",
                "k": "keep — stop targeting this provider (instructions.yaml)",
                "s": "skip",
            }, read_only))
            if choice == "o":
                resolutions[provider] = "sync"
            elif choice == "k":
                new_targets.pop(provider, None)
            else:
                skipped.append(("instructions", [provider], MISSING))
        elif cell["state"] == MIGRATE:
            index += 1
            print(f"\n[{index}/{total}] instructions — {provider}: content in sync "
                  f"but {cell['legacy']} still loads (target: {cell['path']})")
            choice = ask("", {
                "o": f"migrate — write {cell['path']}, back up and remove "
                     f"{cell['legacy']}",
                "s": "skip",
            })
            if choice == "o":
                resolutions[provider] = "sync"
            else:
                skipped.append(("instructions", [provider], MIGRATE))

    return new_targets, source_updates, resolutions, skipped


def final_instructions(items, new_targets, source_updates, resolutions, home,
                       profile, default_source):
    """-> (writes, removals). writes: (provider, path, content); removals:
    (provider, legacy_path) for migrated legacy files. Promote ripple happens
    here: desired is re-rendered with source_updates layered on top."""
    writes, removals = [], []
    for provider, entry in new_targets.items():
        relpaths = instruction_sources(entry, profile, default_source)
        if not all((INSTRUCTIONS_ROOT / r).exists() or r in source_updates
                   for r in relpaths):
            continue
        desired, _ = render_instruction(relpaths, overrides=source_updates)
        cell = items.get(provider)
        if cell and cell["state"] != IN_SYNC and provider not in resolutions:
            continue  # skipped: leave both sides alone
        target_live = cell["target_live"] if cell else None
        path = cell["path"] if cell else instruction_path(entry["path"], home)
        if target_live != desired:
            writes.append((provider, path, desired))
        if cell and cell.get("legacy") and resolutions.get(provider) == "sync":
            removals.append((provider, cell["legacy"]))
    return writes, removals


def write_instruction_files(writes, home, stamp):
    """Write finalized provider instruction files with backups.

    A provider path may be a legacy convenience symlink to another provider's
    file. Detach it before writing so provider-specific extras cannot overwrite
    the shared target (or be overwritten by the next provider write).
    """
    for provider, path, content in writes:
        backup(path, home, stamp)
        if path.is_symlink():
            path.unlink()
        private_mkdir(path.parent)
        path.write_text(content)


# ---------------------------------------------------------------- plan output

STATE_MARK = {
    IN_SYNC: "in sync",
    ADDED: "+ added",
    MODIFIED: "~ modified",
    MISSING: "x missing",
    UNLINKED: "! unlinked",
    UNTARGETED: "+ untargeted",
    ORPHANED: "- orphaned",
    FOREIGN: "> foreign",
    MIGRATE: "> migrate",
}


def print_matrix(title, items, columns):
    drifted = {
        name: cells for name, cells in items.items()
        if any(c["state"] in DRIFT_STATES or c["state"] == FOREIGN for c in cells.values())
    }
    print(f"\n{title} — {len(drifted)} item(s) need attention")
    if not drifted:
        return drifted
    width = max(len(name) for name in drifted) + 2
    header = "  " + "ITEM".ljust(width) + "".join(c.ljust(16) for c in columns)
    print(header)
    for name, cells in drifted.items():
        row = "  " + name.ljust(width)
        for client in columns:
            cell = cells.get(client)
            row += (STATE_MARK[cell["state"]] if cell else "n/a").ljust(16)
        print(row)
    return drifted


# ---------------------------------------------------------------- reconcile

def filter_choices(choices, read_only):
    """Read-only mode may sync or skip, never promote/keep/import: every verb
    that would rewrite canonical files (p/k/t) is removed from the menu."""
    if not read_only:
        return choices
    return {key: label for key, label in choices.items() if key in ("o", "s")}


def ask(prompt, choices):
    """choices: ordered {key: label}."""
    menu = "  " + "\n  ".join(f"({key}) {label}" for key, label in choices.items())
    while True:
        try:
            answer = input(f"{menu}\n> ").strip().lower()
        except EOFError:
            sys.exit("\naborted: no answer on stdin")
        if answer in choices:
            return answer
        print(f"  pick one of: {', '.join(choices)}")


def version_groups(cells, state):
    """Group clients whose live config is byte-identical -> one decision each."""
    groups = {}
    for client, cell in cells.items():
        if cell["state"] == state:
            groups.setdefault(norm(cell["live"]), []).append(client)
    return groups


def reconcile_mcps(items, servers, secret_map, read_only=False):
    """Mutates a deep copy of servers; returns (new_servers, resolutions, skips).
    resolutions: {(name, client): 'sync'|'remove'}; 'sync' = regenerate from new
    canonical, 'remove' = delete from the provider. Skipped cells keep live."""
    new_servers = json.loads(json.dumps(servers))
    resolutions = {}
    skipped = []

    drifted = [
        (name, cells) for name, cells in items.items()
        if any(c["state"] in DRIFT_STATES for c in cells.values())
    ]
    for index, (name, cells) in enumerate(drifted, 1):
        entry = new_servers.get(name)
        print(f"\n[{index}/{len(drifted)}] {name} (mcp)")

        if entry is None:
            # Brand-new item: one decision per distinct version.
            for content, clients in version_groups(cells, ADDED).items():
                live = cells[clients[0]]["live"]
                print(f"  added in {', '.join(clients)} — not in canonical:")
                print("    " + render(live, secret_map))
                choice = ask("", filter_choices({
                    "k": f"keep — import into servers.json, targets: {', '.join(clients)}",
                    "o": "overwrite — remove it from those provider(s)",
                    "s": "skip — leave both, ask next apply",
                }, read_only))
                if choice == "k":
                    imported = reverse_substitute(live, secret_map)
                    if name in new_servers:  # a second, different version was kept
                        new_servers[name]["clients"] += clients
                        for client in clients:
                            new_servers[name][client] = imported
                    else:
                        new_servers[name] = {"clients": list(clients), "config": imported}
                    resolutions.update({(name, c): "sync" for c in clients})
                elif choice == "o":
                    resolutions.update({(name, c): "remove" for c in clients})
                else:
                    skipped.append((name, clients, ADDED))
            continue

        # Known item: modified versions first, then missing, then untargeted.
        for content, clients in version_groups(cells, MODIFIED).items():
            live = cells[clients[0]]["live"]
            desired = cells[clients[0]]["desired"]
            print(f"  modified in {', '.join(clients)}:")
            print("    canonical would generate: " + render(desired, secret_map))
            print("    live:                     " + render(live, secret_map))
            choice = ask("", filter_choices({
                "p": "promote — this becomes the canonical base for every provider",
                "k": "keep — store as per-client override(s), base untouched",
                "o": "overwrite — regenerate from canonical",
                "s": "skip",
            }, read_only))
            if choice == "p":
                entry["config"] = reverse_substitute(live, secret_map)
                for client in clients:
                    entry.pop(client, None)  # their change is canon now
                resolutions.update({(name, c): "sync" for c in clients})
            elif choice == "k":
                for client in clients:
                    entry[client] = reverse_substitute(cells[client]["live"], secret_map)
                resolutions.update({(name, c): "sync" for c in clients})
            elif choice == "o":
                resolutions.update({(name, c): "sync" for c in clients})
            else:
                skipped.append((name, clients, MODIFIED))

        for client, cell in cells.items():
            if cell["state"] == MISSING:
                print(f"  missing in {client} (canonical targets it)")
                choice = ask("", filter_choices({
                    "o": "overwrite — re-add it from canonical",
                    "k": "keep — stop targeting this provider",
                    "s": "skip",
                }, read_only))
                if choice == "o":
                    resolutions[(name, client)] = "sync"
                elif choice == "k":
                    entry["clients"] = [c for c in entry["clients"] if c != client]
                    entry.pop(client, None)
                    resolutions[(name, client)] = "remove"
                else:
                    skipped.append((name, [client], MISSING))
            elif cell["state"] == UNTARGETED:
                print(f"  present in {client}, but canonical does not target it:")
                print("    " + render(cell["live"], secret_map))
                choice = ask("", filter_choices({
                    "k": "keep — target this provider in canonical",
                    "o": "overwrite — remove it from the provider",
                    "s": "skip",
                }, read_only))
                if choice == "k":
                    entry["clients"].append(client)
                    imported = reverse_substitute(cell["live"], secret_map)
                    if norm(cell["live"]) != norm(entry.get("config")):
                        entry[client] = imported
                    resolutions[(name, client)] = "sync"
                elif choice == "o":
                    resolutions[(name, client)] = "remove"
                else:
                    skipped.append((name, [client], UNTARGETED))

    return new_servers, resolutions, skipped


def reconcile_skills(items, canonical, targets, home, profile, read_only=False):
    """-> (ops, new_targets, skipped). ops: (action, name, agent_or_None, src, dest).
    new_targets is the (possibly rewritten) Skills/skills.json content."""
    ops = []
    skipped = []
    new_targets = {name: dict(entry) for name, entry in targets.items()}

    def clients_of(name):
        return configured_skill_clients(name, new_targets)

    def set_clients(name, clients):
        ordered = [a for a in SKILL_AGENTS if a in clients]
        entry = dict(new_targets.get(name, {}))
        if ordered == list(SKILL_AGENTS):
            entry.pop("clients", None)  # all agents = the sparse client default
        else:
            entry["clients"] = ordered
        if entry:
            new_targets[name] = entry
        else:
            new_targets.pop(name, None)

    drifted = [
        (name, cells) for name, cells in items.items()
        if any(c["state"] in DRIFT_STATES for c in cells.values())
    ]
    for index, (name, cells) in enumerate(drifted, 1):
        header_shown = False

        def show_header():
            nonlocal header_shown
            if not header_shown:
                print(f"\n[{index}/{len(drifted)}] {name} (skill)")
                header_shown = True

        added = {a: c for a, c in cells.items() if c["state"] == ADDED}
        if added:
            show_header()
            # group identical copies -> one decision
            groups = {}
            for agent, cell in added.items():
                groups.setdefault(cell["digest"], []).append(agent)
            for digest, agents in groups.items():
                src = Path(added[agents[0]]["path"])
                print(f"  added in {', '.join(agents)}: {src}")
                active_clients = profile.get(
                    "skill_clients", list(SKILL_AGENTS))
                choice = ask("", filter_choices({
                    "k": "keep — import into canonical, target ALL profile clients",
                    "t": f"keep here — import, target only: {', '.join(agents)}",
                    "o": "overwrite — remove it from the agent(s) (backed up)",
                    "s": "skip",
                }, read_only))
                if choice in ("k", "t"):
                    ops.append(("import", name, None, src, CANONICAL_SKILLS / name))
                    chosen = active_clients if choice == "k" else agents
                    set_clients(name, chosen)
                    for agent in chosen:
                        ops.append(("link", name, agent, CANONICAL_SKILLS / name,
                                    home / SKILL_AGENTS[agent] / name))
                elif choice == "o":
                    for agent in agents:
                        ops.append(("remove", name, agent, None,
                                    Path(added[agent]["path"])))
                else:
                    skipped.append((name, agents, ADDED))

        orphaned = [a for a, c in cells.items() if c["state"] == ORPHANED]
        if orphaned:
            show_header()
            print(f"  canonical skill removed; linked in {', '.join(orphaned)}")
            choice = ask("", filter_choices({
                "o": "overwrite — remove links from those agent(s) (backed up)",
                "s": "skip",
            }, read_only))
            if choice == "o":
                for agent in orphaned:
                    ops.append(("remove", name, agent, None,
                                home / SKILL_AGENTS[agent] / name))
            else:
                skipped.append((name, orphaned, ORPHANED))

        missing = [a for a, c in cells.items() if c["state"] == MISSING]
        if missing and name in canonical:
            show_header()
            print(f"  missing in {', '.join(missing)} (canonical targets them)")
            choice = ask("", filter_choices({
                "o": "overwrite — link from canonical",
                "k": "keep — stop targeting these agent(s) (Skills/skills.json)",
                "s": "skip",
            }, read_only))
            if choice == "o":
                for agent in missing:
                    ops.append(("link", name, agent, CANONICAL_SKILLS / name,
                                home / SKILL_AGENTS[agent] / name))
            elif choice == "k":
                set_clients(name, [a for a in clients_of(name) if a not in missing])
            else:
                skipped.append((name, missing, MISSING))

        for agent, cell in cells.items():
            if cell["state"] == MIGRATE and agent == "codex":
                show_header()
                print("  codex points at the shared skill; it needs a generated Codex view")
                choice = ask("", filter_choices({
                    "o": "overwrite — generate the Codex view and relink",
                    "s": "skip",
                }, read_only))
                if choice == "o":
                    ops.append(("link", name, agent, CANONICAL_SKILLS / name,
                                home / SKILL_AGENTS[agent] / name))
                else:
                    skipped.append((name, [agent], MIGRATE))
            elif cell["state"] == MODIFIED and agent == "codex":
                show_header()
                print("  generated Codex view differs from canonical")
                choice = ask("", filter_choices({
                    "o": "overwrite — regenerate the Codex view",
                    "s": "skip",
                }, read_only))
                if choice == "o":
                    ops.append(("link", name, agent, CANONICAL_SKILLS / name,
                                home / SKILL_AGENTS[agent] / name))
                else:
                    skipped.append((name, [agent], MODIFIED))
            elif cell["state"] == UNLINKED:
                show_header()
                target = home / SKILL_AGENTS[agent] / name
                if cell["identical"]:
                    comparison = "the generated view" if agent == "codex" else "canonical"
                    link_target = "generated view" if agent == "codex" else "canonical symlink"
                    print(f"  unlinked in {agent} (content identical to {comparison})")
                    choice = ask("", filter_choices({
                        "o": f"overwrite — replace the copy with the {link_target}",
                        "s": "skip",
                    }, read_only))
                    if choice == "o":
                        ops.append(("link", name, agent, CANONICAL_SKILLS / name, target))
                    else:
                        skipped.append((name, [agent], UNLINKED))
                elif agent == "codex":
                    print("  unlinked in codex and content DIFFERS from the generated view")
                    choice = ask("", filter_choices({
                        "o": "overwrite — discard the local edits and regenerate (backed up)",
                        "s": "skip",
                    }, read_only))
                    if choice == "o":
                        ops.append(("link", name, agent, CANONICAL_SKILLS / name, target))
                    else:
                        skipped.append((name, [agent], UNLINKED))
                else:
                    print(f"  unlinked in {agent} and content DIFFERS from canonical")
                    choice = ask("", filter_choices({
                        "k": "keep — pull the edited content into canonical, then relink",
                        "o": "overwrite — discard the local edits, relink (backed up)",
                        "s": "skip",
                    }, read_only))
                    if choice == "k":
                        ops.append(("import", name, None, target, CANONICAL_SKILLS / name))
                        ops.append(("link", name, agent, CANONICAL_SKILLS / name, target))
                    elif choice == "o":
                        ops.append(("link", name, agent, CANONICAL_SKILLS / name, target))
                    else:
                        skipped.append((name, [agent], UNLINKED))
            elif cell["state"] == UNTARGETED:
                show_header()
                target = home / SKILL_AGENTS[agent] / name
                detail = "canonical symlink" if cell["kind"] == "link" else (
                    "real copy, identical" if cell["identical"]
                    else "real copy, content DIFFERS from canonical")
                exclusion = ("the active profile" if cell.get("profile_excluded")
                             else "canonical")
                print(f"  present in {agent} ({detail}), but {exclusion} does not target it")
                keep_label = "keep — target this agent in Skills/skills.json"
                if cell["kind"] == "dir":
                    if agent == "codex":
                        keep_label += ", replace it with the generated Codex view"
                    else:
                        keep_label += (", relink the copy" if cell["identical"] else
                                       "; edits go into canonical (ALL agents), then relink")
                choices = {
                    "o": "overwrite — remove it from the agent (backed up)",
                    "s": "skip",
                }
                if not cell.get("profile_excluded"):
                    choices = {"k": keep_label, **choices}
                choice = ask("", filter_choices(choices, read_only))
                if choice == "k":
                    set_clients(name, clients_of(name) + [agent])
                    if cell["kind"] == "dir":
                        if not cell["identical"] and agent != "codex":
                            ops.append(("import", name, None, target,
                                        CANONICAL_SKILLS / name))
                        ops.append(("link", name, agent, CANONICAL_SKILLS / name, target))
                elif choice == "o":
                    ops.append(("remove", name, agent, None, target))
                else:
                    skipped.append((name, [agent], UNTARGETED))
            elif cell["state"] == FOREIGN:
                show_header()
                print(f"  {agent}: symlink points elsewhere ({cell['dest']}) — left alone")

    return ops, new_targets, skipped


# ---------------------------------------------------------------- sync (--sync)

# Every apply records a fingerprint of each provider cell that ends the run
# matching canonical. `apply --sync` overwrites a drifted cell only while its
# live content still equals that recorded render: the drift then came from
# canonical (a pull, a fragment edit), not from someone editing the live file.
# Fingerprints are hashes, so resolved secrets never reach the state file.

def rendered_path(home):
    return state_dir(home) / "rendered.json"


def load_rendered(home):
    path = rendered_path(home)
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text())
    except Exception as exc:
        sys.exit(f"error: cannot parse {path}: {exc}")


def save_rendered(home, records):
    path = rendered_path(home)
    private_mkdir(path.parent)
    path.write_text(json.dumps(records, indent=2, sort_keys=True) + "\n")
    os.chmod(path, 0o600)


def fingerprint(text):
    return hashlib.sha256(text.encode()).hexdigest()


def mcp_fingerprint(live):
    return fingerprint(norm(live))


def skill_fingerprint(home, agent, name):
    """Non-Codex agents link straight to canonical, so the link itself is the
    render. Codex reads a generated copy whose content can be edited."""
    if agent == "codex":
        generated = codex_generated_skills_dir(home) / name
        return dir_digest(generated) if generated.is_dir() else None
    target = home / SKILL_AGENTS[agent] / name
    return "link" if target.is_symlink() else None


def sync_decision(records, domain, item, provider, live_fingerprint):
    """-> None to overwrite, else the reason to leave the cell alone."""
    recorded = records.get(domain, {}).get(item, {}).get(provider)
    if recorded is None:
        return "no previous render recorded"
    if live_fingerprint != recorded:
        return "live edited since last apply"
    return None


def missing_decision(records, domain, item, provider):
    """A canonical item never rendered here is new: write it. One that was
    rendered and is now gone was deleted live: leave it."""
    if records.get(domain, {}).get(item, {}).get(provider) is not None:
        return "deleted live since last apply"
    return None


def sync_mcps(items, records):
    """-> (resolutions, skipped) using reconcile_mcps' resolution vocabulary."""
    resolutions, skipped = {}, []
    for name, cells in items.items():
        for client, cell in cells.items():
            state = cell["state"]
            if state == MISSING:
                reason = missing_decision(records, "mcps", name, client)
                action = "sync"
            elif state == MODIFIED:
                reason = sync_decision(records, "mcps", name, client,
                                       mcp_fingerprint(cell["live"]))
                action = "sync"
            elif state in (ADDED, UNTARGETED):
                # canonical dropped the server or this client
                reason = sync_decision(records, "mcps", name, client,
                                       mcp_fingerprint(cell["live"]))
                action = "remove"
            else:
                continue
            if reason is None:
                resolutions[(name, client)] = action
            else:
                skipped.append((name, [client], state, reason))
    return resolutions, skipped


def sync_skills(items, canonical, home, records):
    """-> (ops, skipped). Real copies (unlinked) and untargeted links always
    need an interactive decision."""
    ops, skipped = [], []
    for name, cells in items.items():
        for agent, cell in cells.items():
            state = cell["state"]
            target = home / SKILL_AGENTS[agent] / name
            if state == MISSING and name in canonical:
                reason = missing_decision(records, "skills", name, agent)
                op = ("link", name, agent, CANONICAL_SKILLS / name, target)
            elif state == MODIFIED and agent == "codex":
                reason = sync_decision(records, "skills", name, agent,
                                       skill_fingerprint(home, agent, name))
                op = ("link", name, agent, CANONICAL_SKILLS / name, target)
            elif state == ORPHANED:
                reason = sync_decision(records, "skills", name, agent,
                                       skill_fingerprint(home, agent, name))
                op = ("remove", name, agent, None, target)
            elif state in DRIFT_STATES:
                reason, op = "needs an interactive decision", None
            else:
                continue
            if reason is None:
                ops.append(op)
            else:
                skipped.append((name, [agent], state, reason))
    return ops, skipped


def sync_instructions(items, records):
    """-> (resolutions, skipped). Legacy-path migrations stay interactive."""
    resolutions, skipped = {}, []
    for provider, cell in items.items():
        state = cell["state"]
        if state == IN_SYNC:
            continue
        if cell.get("legacy") is not None:
            reason = "legacy path needs an interactive migrate"
        elif state == MISSING:
            reason = missing_decision(records, "instructions", provider, "file")
        elif state == MODIFIED:
            reason = sync_decision(records, "instructions", provider, "file",
                                   fingerprint(cell["live"]))
        else:
            reason = "needs an interactive decision"
        if reason is None:
            resolutions[provider] = "sync"
        else:
            skipped.append(("instructions", [provider], state, reason))
    return resolutions, skipped


def current_renders(mcp_items, skill_rows, instr_items, home):
    """Fingerprints of every cell that matches canonical right now, plus the
    cells still drifted (whose previous record must survive)."""
    renders = {"mcps": {}, "skills": {}, "instructions": {}}
    drifted = {"mcps": set(), "skills": set(), "instructions": set()}
    for name, cells in mcp_items.items():
        for client, cell in cells.items():
            if cell["state"] == IN_SYNC:
                renders["mcps"].setdefault(name, {})[client] = \
                    mcp_fingerprint(cell["live"])
            else:
                drifted["mcps"].add((name, client))
    for name, agents in skill_rows.items():
        for agent, state in agents.items():
            if state == IN_SYNC:
                value = skill_fingerprint(home, agent, name)
                if value is not None:
                    renders["skills"].setdefault(name, {})[agent] = value
            else:
                drifted["skills"].add((name, agent))
    for provider, cell in instr_items.items():
        if cell["state"] == IN_SYNC:
            renders["instructions"][provider] = {"file": fingerprint(cell["live"])}
        else:
            drifted["instructions"].add((provider, "file"))
    return renders, drifted


def merge_renders(records, domains, renders, drifted):
    """Rebuild each domain in scope: fresh in-sync fingerprints win, drifted
    cells keep their old record, and cells gone from both sides are dropped."""
    merged = {domain: dict(entries) for domain, entries in records.items()}
    for domain in domains:
        old = records.get(domain, {})
        new = {item: dict(cells) for item, cells in renders[domain].items()}
        for item, provider in drifted[domain]:
            value = old.get(item, {}).get(provider)
            if value is not None:
                new.setdefault(item, {})[provider] = value
        merged[domain] = new
    return merged


def skill_render_rows(home, targets, profile):
    """{name: {agent: state}} for every targeted canonical skill, including
    fully in-sync rows that plan_skills drops."""
    rows = {}
    if not CANONICAL_SKILLS.is_dir():
        return rows
    for path in sorted(CANONICAL_SKILLS.iterdir()):
        if not path.is_dir() or path.name.startswith("."):
            continue
        for agent in skill_clients(path.name, targets, profile):
            target = home / SKILL_AGENTS[agent] / path.name
            cell = classify_skill(target, path, agent, home) \
                if target.exists() or target.is_symlink() else {"state": MISSING}
            if cell is not None:
                rows.setdefault(path.name, {})[agent] = cell["state"]
    # orphaned links outlive their canonical skill; keep their records
    drift, _ = plan_skills(home, targets, profile)
    for name, cells in drift.items():
        for agent, cell in cells.items():
            if cell["state"] != IN_SYNC:
                rows.setdefault(name, {})[agent] = cell["state"]
    return rows


def record_renders(home, genmod, env, profile, platform, scope):
    """Re-read canonical and live after this apply and save fingerprints of
    what now matches canonical. scope: the domains apply looked at."""
    mcp_items, skill_rows, instr_items = {}, {}, {}
    if "mcps" in scope:
        servers = genmod.load_servers()
        in_scope_servers, out_of_scope = partition_servers(
            genmod, servers, profile, platform, env)
        mcp_items, _ = plan_mcps(genmod, in_scope_servers, env, home,
                                 ignore=out_of_scope, platform=platform)
    if "skills" in scope:
        skill_rows = skill_render_rows(
            home, load_skill_targets(load_profiles()), profile)
    if "instructions" in scope:
        targets, default_source = load_instruction_targets()
        instr_items = plan_instructions(targets, home, profile, default_source)
    renders, drifted = current_renders(mcp_items, skill_rows, instr_items, home)
    save_rendered(home, merge_renders(load_rendered(home), scope, renders, drifted))


# ---------------------------------------------------------------- preview + write

def final_mcp_state(genmod, new_servers, env, live_all, resolutions, plan_items):
    """Per client: start from live, apply resolutions, regenerate the rest.
    Skipped drift keeps its live value; everything else follows canonical —
    which is exactly where promote ripple shows up on previously in-sync cells."""
    final = {}
    for client in live_all:
        state = dict(live_all[client])
        for name, entry in new_servers.items():
            desired = desired_mcp(genmod, name, entry, client, env)
            resolution = resolutions.get((name, client))
            if resolution == "remove":
                state.pop(name, None)
                continue
            if resolution == "sync":
                if desired is None:
                    state.pop(name, None)
                else:
                    state[name] = desired
                continue
            cell = plan_items.get(name, {}).get(client)
            if cell and cell["state"] in DRIFT_STATES:
                continue  # skipped: user said leave both sides alone
            if desired is not None:
                state[name] = desired
        # non-canonical items the user chose to remove (overwrite on 'added')
        for (name, target_client), action in resolutions.items():
            if target_client == client and action == "remove" and name not in new_servers:
                state.pop(name, None)
        final[client] = state
    return final


def codex_toml_section(final_codex, genmod):
    lines = [
        "# Managed by ~/Agents/Config/scripts/apply.py (canonical: MCPs/servers.json)",
        "",
    ]
    for name in sorted(final_codex, key=str.lower):
        # final_codex includes app-managed servers that must round-trip without
        # losing transport-defining fields such as `url`.
        config = dict(final_codex[name])
        env = config.pop("env", None)
        table = name if name.replace("_", "").replace("-", "").isalnum() else json.dumps(name)
        lines.append(f"[mcp_servers.{table}]")
        for key in sorted(config):
            lines.append(f"{key} = {genmod.toml_value(config[key])}")
        lines.append("")
        if env:
            lines.append(f"[mcp_servers.{table}.env]")
            for key in sorted(env):
                lines.append(f"{key} = {genmod.toml_value(env[key])}")
            lines.append("")
    return "\n".join(lines)


def backup(path, home, stamp):
    """Copy path into ~/.local/state/agents-config/backups/<stamp>/ (0700 dirs:
    backed-up provider configs carry resolved secrets)."""
    if path.exists() or path.is_symlink():
        dest = state_dir(home) / "backups" / stamp / str(path).lstrip("/")
        # One run can write a file twice (codex config: MCPs, then memory);
        # the first copy is the pre-run original, so keep it.
        if dest.exists() or dest.is_symlink():
            return
        private_mkdir(dest.parent)
        if path.is_dir() and not path.is_symlink():
            shutil.copytree(path, dest, symlinks=True)
        else:
            shutil.copy2(path, dest, follow_symlinks=False)
            if dest.is_file() and not dest.is_symlink():
                os.chmod(dest, 0o600)


def write_mcp_configs(final, live_all, home, genmod, stamp):
    paths = mcp_config_paths(home)
    changed = []
    for client in final:
        if norm(final[client]) == norm(live_all[client]):
            continue
        path = paths[client]
        backup(path, home, stamp)
        private_mkdir(path.parent)
        if client == "cursor":
            path.write_text(json.dumps({"mcpServers": final[client]}, indent=2) + "\n")
        elif client in ("claude-code", "claude-desktop", "antigravity"):
            raw = path.read_text().strip() if path.exists() else ""
            data = json.loads(raw) if raw else {}
            data["mcpServers"] = final[client]
            path.write_text(json.dumps(data, indent=2) + "\n")
        else:  # codex: replace only the [mcp_servers.*] tables
            import re
            content = path.read_text() if path.exists() else ""
            content = re.sub(
                r"\n\[mcp_servers(?:\.[^\]\n]+)?\][\s\S]*?(?=\n\[[^\]\n]+\]|\Z)",
                "", content,
            )
            # The section below re-adds the marker; the Codex app appends its
            # own tables after ours, so an old marker can be stranded anywhere.
            content = re.sub(
                r"(?m)^# Managed by ~/Agents/Config/scripts/apply\.py[^\n]*\n?",
                "", content,
            )
            content = content.rstrip() + "\n\n" + codex_toml_section(final[client], genmod).rstrip() + "\n"
            path.write_text(content)
        os.chmod(path, 0o600)
        changed.append(client)
    return changed


def apply_skill_ops(ops, home, stamp):
    applied = []
    for action, name, agent, src, dest in ops:
        if action == "import":
            if dest.exists():
                backup(dest, home, stamp)
                shutil.rmtree(dest)
            shutil.copytree(src, dest, symlinks=True,
                            ignore=shutil.ignore_patterns(".DS_Store"))
        elif action == "link":
            link_src = src
            generated_changed = False
            if agent == "codex":
                link_src = codex_generated_skills_dir(home) / name
                generated_changed = write_codex_skill_view(src, link_src, home, stamp)
            if dest.is_symlink() and dest.resolve() == link_src.resolve():
                if generated_changed:
                    applied.append((action, name, agent))
                continue
            if dest.exists() or dest.is_symlink():
                backup(dest, home, stamp)
                if dest.is_dir() and not dest.is_symlink():
                    shutil.rmtree(dest)
                else:
                    dest.unlink()
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.symlink_to(link_src)
        elif action == "remove":
            backup(dest, home, stamp)
            if dest.is_dir() and not dest.is_symlink():
                shutil.rmtree(dest)
            else:
                dest.unlink()
            if agent == "codex":
                generated = codex_generated_skills_dir(home) / name
                if generated.exists() or generated.is_symlink():
                    backup(generated, home, stamp)
                    if generated.is_dir() and not generated.is_symlink():
                        shutil.rmtree(generated)
                    else:
                        generated.unlink()
        applied.append((action, name, agent))
    return applied


# ---------------------------------------------------------------- memory

# Built-in agent memory stays off on every profile: a correction belongs in
# architecture, a test, a skill, or an instruction (base.md "Corrections"),
# not in per-machine notes nobody reviews. Off is policy, not a reconcile
# choice, so drift here is always overwritten.

def memory_paths(home):
    return {
        "claude-code": home / ".claude/settings.json",
        "codex": home / ".codex/config.toml",
    }


def memory_leftovers(home):
    """Memory files still on disk; only the migrate-memories skill moves them."""
    files = sorted(home.glob(".claude/projects/*/memory/*"))
    # Codex versions each memory store (memories, memories_v2, ...). Skysight
    # is Chronicle's screen-activity log, kept on purpose, not agent memory.
    # Skip hidden metadata directories such as .git and .codex-baseline.
    for codex in sorted(home.glob(".codex/memories*")):
        if codex.is_dir():
            files += sorted(
                p for p in codex.rglob("*")
                if p.is_file()
                and "skysight" not in p.relative_to(codex).parts
                and not any(part.startswith(".") for part in p.relative_to(codex).parts)
            )
    return [p for p in files if p.is_file()]


def plan_memory(home):
    """-> {client: path} for each client whose memory switch is not off."""
    paths = memory_paths(home)
    drift = {}
    claude = paths["claude-code"]
    settings = json.loads(claude.read_text()) if claude.exists() else {}
    if settings.get("autoMemoryEnabled") is not False:
        drift["claude-code"] = claude
    codex = paths["codex"]
    config = tomllib.loads(codex.read_text()) if codex.exists() else {}
    if config.get("features", {}).get("memories") is not False:
        drift["codex"] = codex
    return drift


def codex_memory_off(content):
    """Set `memories = false` in [features], preserving everything else."""
    import re
    table = re.search(r"(?m)^\[features\][ \t]*\n", content)
    if table is None:
        sep = "\n\n" if content.strip() else ""
        return content.rstrip("\n") + sep + "[features]\nmemories = false\n"
    start = table.end()
    following = re.search(r"(?m)^\[", content[start:])
    end = start + following.start() if following else len(content)
    body = content[start:end]
    if re.search(r"(?m)^memories\s*=", body):
        body = re.sub(r"(?m)^memories\s*=.*$", "memories = false", body)
    else:
        body = "memories = false\n" + body
    return content[:start] + body + content[end:]


def print_memory_plan(drift, leftovers):
    print(f"\nMEMORY PLAN — {len(drift)} client(s) with memory on, "
          f"{len(leftovers)} memory file(s) not migrated")
    for client, path in drift.items():
        print(f"  {client}: memory on ({path}) — apply turns it off")
    if leftovers:
        print("  leftover memory files: run the migrate-memories skill")
        for path in leftovers:
            print(f"    {path}")


def write_memory_off(drift, stamp, home):
    for client, path in drift.items():
        backup(path, home, stamp)
        private_mkdir(path.parent)
        if client == "claude-code":
            settings = json.loads(path.read_text()) if path.exists() else {}
            settings["autoMemoryEnabled"] = False
            path.write_text(json.dumps(settings, indent=2) + "\n")
        else:
            content = codex_memory_off(path.read_text() if path.exists() else "")
            # A dotted `features.memories` key elsewhere would survive the table
            # edit; refuse rather than report a switch that is still on.
            if tomllib.loads(content).get("features", {}).get("memories") is not False:
                sys.exit(f"error: could not turn off memories in {path}; edit it by hand")
            path.write_text(content)
        os.chmod(path, 0o600)


# ---------------------------------------------------------------- settings

# Managed client policy settings (instruction loading and history retention).
# Like memory, this is policy rather than a reconcile choice, so drift is
# always overwritten.

# Codex stops adding AGENTS.md files at this combined size. Its 32 KiB default
# is smaller than the largest work repo files, which end with security rules.
CODEX_DOC_MAX_BYTES = 128 * 1024

# Claude Code prunes local session transcripts after 30 days by default.
# Keep ~10 years (its documented long-retention value; 0 disables persistence
# instead of disabling cleanup). A higher local value is kept.
CLAUDE_CLEANUP_PERIOD_DAYS = 3650


def duplicate_instruction_file(home):
    """The generic AGENTS.md, which Claude Code also loads as a parent-directory
    project file although it renders the same fragments as ~/.claude/CLAUDE.md."""
    return str(home / "AGENTS.md")


def claude_needs_cleanup_period(settings):
    days = settings.get("cleanupPeriodDays")
    return (not isinstance(days, int) or isinstance(days, bool)
            or days < CLAUDE_CLEANUP_PERIOD_DAYS)


def plan_settings(home):
    """-> {client: path} for each client missing a managed client setting."""
    paths = memory_paths(home)
    drift = {}
    claude = paths["claude-code"]
    settings = json.loads(claude.read_text()) if claude.exists() else {}
    if (duplicate_instruction_file(home) not in settings.get("claudeMdExcludes", [])
            or claude_needs_cleanup_period(settings)):
        drift["claude-code"] = claude
    codex = paths["codex"]
    config = tomllib.loads(codex.read_text()) if codex.exists() else {}
    if config.get("project_doc_max_bytes", 0) < CODEX_DOC_MAX_BYTES:
        drift["codex"] = codex
    return drift


def codex_doc_limit(content):
    """Set the top-level project_doc_max_bytes, preserving everything else."""
    import re
    line = f"project_doc_max_bytes = {CODEX_DOC_MAX_BYTES}\n"
    table = re.search(r"(?m)^\[", content)
    end = table.start() if table else len(content)
    top = re.sub(r"(?m)^project_doc_max_bytes\s*=.*\n?", "", content[:end])
    return line + top + content[end:]


def print_settings_plan(drift):
    print(f"\nSETTINGS PLAN — {len(drift)} client(s) to update")
    for client, path in drift.items():
        print(f"  {client}: client settings ({path})")


def write_settings(drift, stamp, home):
    for client, path in drift.items():
        backup(path, home, stamp)
        private_mkdir(path.parent)
        if client == "claude-code":
            settings = json.loads(path.read_text()) if path.exists() else {}
            exclude = duplicate_instruction_file(home)
            excludes = settings.setdefault("claudeMdExcludes", [])
            if exclude not in excludes:
                excludes.append(exclude)
            if claude_needs_cleanup_period(settings):
                settings["cleanupPeriodDays"] = CLAUDE_CLEANUP_PERIOD_DAYS
            path.write_text(json.dumps(settings, indent=2) + "\n")
        else:
            content = codex_doc_limit(path.read_text() if path.exists() else "")
            tomllib.loads(content)  # never write a config Codex cannot parse
            path.write_text(content)
        os.chmod(path, 0o600)


# ---------------------------------------------------------------- main

def emit_json_plan(mcp_items, skill_items, instr_items, secret_map, profile_name,
                   memory_drift=None, memory_files=None, settings_drift=None):
    def cells_out(items, mask_live):
        out = {}
        for name, cells in items.items():
            row = {}
            for client, cell in cells.items():
                slim = {"state": cell["state"]}
                if mask_live and cell.get("live") is not None:
                    slim["live"] = reverse_substitute(cell["live"], secret_map)
                row[client] = slim
            out[name] = row
        return out

    print(json.dumps({
        "profile": profile_name,
        "mcps": cells_out(mcp_items, mask_live=True),
        "skills": cells_out(skill_items, mask_live=False),
        "instructions": {
            provider: {"state": cell["state"], "path": str(cell["path"]),
                       "source": cell["source"]}
            for provider, cell in instr_items.items()
        },
        "memory": {
            "enabled": sorted(memory_drift or {}),
            "leftovers": [str(p) for p in memory_files or []],
        },
        "settings": sorted(settings_drift or {}),
    }, indent=2))


def detect_platform():
    if sys.platform == "darwin":
        return "darwin"
    if sys.platform.startswith("linux"):
        return "linux"
    return sys.platform


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Reconciling apply for Agent-config")
    parser.add_argument("command", nargs="?", choices=["plan", "apply"],
                        help="plan: show drift and exit (read-only); apply: reconcile")
    parser.add_argument("--plan", action="store_true", help="alias for the plan command")
    parser.add_argument("--json", action="store_true", help="with plan: JSON output")
    parser.add_argument("--only", choices=["mcps", "skills", "instructions", "memory", "settings"],
                        help="limit scope")
    parser.add_argument("--sync", action="store_true",
                        help="with apply: no prompts; overwrite only drift that "
                        "came from canonical, skip and list live edits")
    parser.add_argument("--profile", help="profile from profiles.yaml "
                        "(saved on apply; required on first run)")
    # test seams: retarget the home directory and platform without a real home
    parser.add_argument("--home", type=Path, default=Path.home(), help=argparse.SUPPRESS)
    parser.add_argument("--platform", choices=["darwin", "linux"],
                        default=detect_platform(), help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    args.plan = args.plan or args.command == "plan"
    if args.sync and args.plan:
        parser.error("--sync applies; it cannot be combined with plan")
    return args


def main():
    args = parse_args()
    in_scope = lambda section: args.only in (None, section)

    profiles = load_profiles()
    profile = resolve_profile(args, profiles)
    run_preflight(profile)
    read_only = effective_mode(profile) == "read-only"
    render_scope = [d for d in ("mcps", "skills", "instructions") if in_scope(d)]
    if not args.plan:
        save_local_config(args.home, {"profile": profile["name"]})

    home = args.home
    genmod = load_genmod()
    servers = {}
    env = path_vars({}, home, profile)
    secret_map = build_secret_map(env)
    servers_in_scope, out_of_scope = {}, {}
    if in_scope("mcps"):
        servers = genmod.load_servers()
        env = path_vars(
            genmod.load_env(strict_permissions=not args.plan), home, profile)
        secret_map = build_secret_map(env)
        validate_servers(servers, profiles)
        servers_in_scope, out_of_scope = partition_servers(
            genmod, servers, profile, args.platform, env)

    skill_targets = load_skill_targets(profiles)
    instr_targets, default_source = load_instruction_targets()

    mcp_items, live_all = ({}, {c: {} for c in MCP_CLIENTS})
    skill_items, canonical_skills = ({}, {})
    instr_items = {}
    if in_scope("mcps"):
        mcp_items, live_all = plan_mcps(genmod, servers_in_scope, env, home,
                                        ignore=out_of_scope,
                                        platform=args.platform)
        if genmod.MISSING_PLACEHOLDERS:
            names = ", ".join(sorted(genmod.MISSING_PLACEHOLDERS))
            message = (f"unresolved placeholder(s): {names} — add them to "
                       "~/.config/agents-config/mcp.env")
            if args.plan:
                print("warning: " + message, file=sys.stderr)
            else:
                sys.exit("error: " + message)
    if in_scope("skills"):
        skill_items, canonical_skills = plan_skills(home, skill_targets, profile)
    if in_scope("instructions"):
        instr_items = plan_instructions(instr_targets, home, profile, default_source)
    memory_drift, memory_files = ({}, [])
    if in_scope("memory"):
        memory_drift, memory_files = plan_memory(home), memory_leftovers(home)
    settings_drift = plan_settings(home) if in_scope("settings") else {}

    if args.plan and args.json:
        emit_json_plan(
            {n: c for n, c in mcp_items.items()
             if any(x["state"] != IN_SYNC for x in c.values())},
            skill_items, instr_items, secret_map, profile["name"],
            memory_drift, memory_files, settings_drift,
        )
        return

    print(f"profile: {profile['name']} ({args.platform}, "
          f"{'read-only' if read_only else 'read-write'})")
    mcp_drift = print_matrix("MCP DRIFT PLAN", mcp_items, list(live_all)) \
        if in_scope("mcps") else {}
    if in_scope("mcps") and out_of_scope:
        for name in sorted(out_of_scope, key=str.lower):
            print(f"  out of scope: {name} — {out_of_scope[name]}")
    header_drift = plan_header_files(genmod, servers_in_scope, env) \
        if in_scope("mcps") else {}
    for path in header_drift:
        print(f"  header file stale: {path}")
    antigravity_mcp_path = mcp_config_paths(home)["antigravity"]
    antigravity_targeted = any(
        "antigravity" in entry.get("clients", [])
        for entry in servers_in_scope.values()
    )
    t3_mcp_links, t3_mcp_conflicts = plan_antigravity_t3_mcp_links(
        home, enabled=antigravity_mcp_path.exists() or antigravity_targeted) \
        if in_scope("mcps") else ([], [])
    for path in t3_mcp_links:
        print(f"  t3 antigravity mcp link needed: {path} -> {antigravity_mcp_path}")
    for path, reason in t3_mcp_conflicts:
        print(f"  t3 antigravity mcp link skipped: {path} ({reason})")
    skill_drift = print_matrix("SKILL DRIFT PLAN", skill_items, list(SKILL_AGENTS)) \
        if in_scope("skills") else {}
    instr_drift = print_instructions_plan(instr_items) \
        if in_scope("instructions") else {}
    if in_scope("memory"):
        print_memory_plan(memory_drift, memory_files)
    if in_scope("settings"):
        print_settings_plan(settings_drift)

    if not mcp_drift and not skill_drift and not instr_drift \
            and not memory_drift and not memory_files and not header_drift \
            and not t3_mcp_links and not settings_drift:
        print("\nEverything in sync. Nothing to do.")
        if not args.plan:
            record_renders(home, genmod, env, profile, args.platform, render_scope)
        return
    if args.plan:
        return

    # ---- reconcile
    new_servers = servers
    resolutions = {}
    mcp_skipped = []
    skill_ops, new_skill_targets, skill_skipped = ([], skill_targets, [])
    new_instr_targets, source_updates, instr_resolutions, instr_skipped = \
        (instr_targets, {}, {}, [])
    sync_skipped = []
    if args.sync:
        records = load_rendered(home)
        resolutions, mcp_sync_skipped = sync_mcps(mcp_drift, records)
        skill_ops, skill_sync_skipped = sync_skills(
            skill_drift, canonical_skills, home, records)
        instr_resolutions, instr_sync_skipped = sync_instructions(
            instr_drift, records)
        sync_skipped = mcp_sync_skipped + skill_sync_skipped + instr_sync_skipped
    elif mcp_drift:
        new_servers, resolutions, mcp_skipped = reconcile_mcps(
            mcp_drift, servers, secret_map, read_only)
    if skill_drift and not args.sync:
        skill_ops, new_skill_targets, skill_skipped = reconcile_skills(
            skill_drift, canonical_skills, skill_targets, home, profile, read_only)
    if instr_drift and not args.sync:
        new_instr_targets, source_updates, instr_resolutions, instr_skipped = \
            reconcile_instructions(instr_items, instr_targets, secret_map, read_only)

    # ---- effect preview (recomputed rows, including promote ripple)
    # out-of-scope MCPs must stay exactly live: never regenerate
    final = final_mcp_state(
        genmod,
        {n: e for n, e in new_servers.items() if n not in out_of_scope},
        env, live_all, resolutions, mcp_items) \
        if in_scope("mcps") else live_all
    instr_ops, instr_removals = final_instructions(
        instr_items, new_instr_targets, source_updates, instr_resolutions, home,
        profile, default_source) \
        if in_scope("instructions") else ([], [])
    print("\nEFFECT PREVIEW")
    any_change = False
    for client in final:
        before, after = live_all[client], final[client]
        for name in sorted(set(before) | set(after), key=str.lower):
            old, new = before.get(name), after.get(name)
            if norm(old) == norm(new):
                continue
            any_change = True
            action = "add" if old is None else "remove" if new is None else "rewrite"
            print(f"  {client}: {action} {name}")
            if new is not None:
                print(f"    -> {render(new, secret_map)}")
    if norm(new_servers) != norm(servers):
        any_change = True
        print("  servers.json: updated (review with git diff after apply)")
    for action, name, agent, src, dest in skill_ops:
        target = f" @ {agent}" if agent else ""
        print(f"  skill {action}: {name}{target}")
        any_change = True
    if new_skill_targets != skill_targets:
        any_change = True
        print("  Skills/skills.json: targeting updated")
        for name in sorted(set(skill_targets) | set(new_skill_targets), key=str.lower):
            old = skill_clients(name, skill_targets, profile)
            new = skill_clients(name, new_skill_targets, profile)
            if old != new:
                print(f"    {name}: {', '.join(old)} -> {', '.join(new) or '(no agents)'}")
    for relpath in sorted(source_updates):
        any_change = True
        print(f"  Instructions/{relpath}: updated (review with git diff after apply)")
    for provider, path, content in instr_ops:
        any_change = True
        print(f"  instructions rewrite: {provider} ({path})")
    for provider, legacy in instr_removals:
        any_change = True
        print(f"  instructions migrate: {provider} — back up and remove {legacy}")
    if new_instr_targets != instr_targets:
        any_change = True
        print("  Instructions/instructions.yaml: targeting updated")
        for provider in sorted(set(instr_targets) | set(new_instr_targets), key=str.lower):
            old, new = instr_targets.get(provider), new_instr_targets.get(provider)
            if old != new:
                print(f"    {provider}: {old or '(untargeted)'} -> {new or '(untargeted)'}")
    for client in memory_drift:
        any_change = True
        print(f"  memory off: {client} ({memory_drift[client]})")
    for client in settings_drift:
        any_change = True
        print(f"  settings: {client} ({settings_drift[client]})")
    for path in header_drift:
        any_change = True
        print(f"  header file: write {path}")
    active_t3_mcp_links = t3_mcp_links if (
        antigravity_mcp_path.exists() or bool(final.get("antigravity"))
    ) else []
    for path in active_t3_mcp_links:
        any_change = True
        print(f"  t3 antigravity mcp link: {path} -> {antigravity_mcp_path}")
    for name, clients, state in mcp_skipped + skill_skipped + instr_skipped:
        print(f"  skipped: {name} ({state} in {', '.join(clients)}) — will re-ask next apply")
    for name, clients, state, reason in sync_skipped:
        print(f"  skipped: {name} ({state} in {', '.join(clients)}): {reason}; "
              "resolve with interactive apply")
    if not any_change:
        print("  no writes needed.")
        record_renders(home, genmod, env, profile, args.platform, render_scope)
        return

    if not args.sync:
        answer = input("\nconfirm? (y/N) ").strip().lower()
        if answer != "y":
            print("aborted. nothing written.")
            return

    # ---- write
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    if read_only:
        assert norm(new_servers) == norm(servers)
        assert not source_updates and new_skill_targets == skill_targets
        assert new_instr_targets == instr_targets
    if norm(new_servers) != norm(servers):
        backup(SERVERS_PATH, home, stamp)
        SERVERS_PATH.write_text(
            json.dumps({"version": 1, "servers": new_servers}, indent=2) + "\n")
    changed_clients = write_mcp_configs(final, live_all, home, genmod, stamp)
    linked_t3_mcps = write_antigravity_t3_mcp_links(active_t3_mcp_links, home, stamp)
    write_header_files(header_drift, home, stamp)
    applied_skills = apply_skill_ops(skill_ops, home, stamp)
    if new_skill_targets != skill_targets:
        backup(SKILLS_MANIFEST, home, stamp)
        write_skill_targets(new_skill_targets)
    for relpath, content in source_updates.items():
        path = INSTRUCTIONS_ROOT / relpath
        backup(path, home, stamp)
        path.write_text(content)
    write_instruction_files(instr_ops, home, stamp)
    for provider, legacy in instr_removals:
        backup(legacy, home, stamp)
        legacy.unlink()
    if new_instr_targets != instr_targets:
        backup(INSTRUCTIONS_MANIFEST, home, stamp)
        write_instruction_targets(new_instr_targets)
    # After the MCP write: all three rewrite ~/.codex/config.toml.
    write_memory_off(memory_drift, stamp, home)
    write_settings(settings_drift, stamp, home)
    record_renders(home, genmod, env, profile, args.platform, render_scope)

    print("\nSUMMARY")
    if norm(new_servers) != norm(servers):
        print(f"  canonical: servers.json updated — review: git -C {CONFIG_ROOT} diff")
    if new_skill_targets != skill_targets:
        print("  canonical: Skills/skills.json updated (per-skill targeting)")
    if source_updates:
        print(f"  canonical: Instructions/ updated ({', '.join(sorted(source_updates))})"
              f" — review: git -C {CONFIG_ROOT} diff")
    if new_instr_targets != instr_targets:
        print("  canonical: Instructions/instructions.yaml updated")
    for provider, path, content in instr_ops:
        print(f"  instructions rewrite: {provider} ({path})")
    for provider, legacy in instr_removals:
        print(f"  instructions migrated: {provider} — removed {legacy}")
    if changed_clients:
        print(f"  providers rewritten: {', '.join(changed_clients)}")
    for path in linked_t3_mcps:
        print(f"  t3 antigravity mcp linked: {path} -> {antigravity_mcp_path}")
    for client in memory_drift:
        print(f"  memory off: {client}")
    for client in settings_drift:
        print(f"  settings: {client}")
    for path in header_drift:
        print(f"  header file: {path}")
    for action, name, agent in applied_skills:
        print(f"  skill {action}: {name}" + (f" @ {agent}" if agent else ""))
    print(f"  backups: {state_dir(home) / 'backups' / stamp} (as needed)")


if __name__ == "__main__":
    main()
