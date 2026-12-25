#!/usr/bin/env python3
"""Tests for scripts/apply.py. Stdlib only. Every test runs against a
temporary home directory so a test run can never touch real agent config.

Run this module (stdlib only):
  python3 -m unittest tests/test_apply.py

Run the full Python test suite (Python 3.11+ with pytest for test_install_*.py):
  uv run --python 3.11 --with pytest python3 -m unittest discover -s tests
  uv run --python 3.11 --with pytest python3 -m pytest
"""

import json
import importlib.util
import os
import subprocess
import tempfile
import tomllib
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class ApplyTestCase(unittest.TestCase):
    """Fresh module + temp home per test: tests may monkeypatch module globals."""

    def setUp(self):
        self.apply = load_module("apply_under_test", REPO / "scripts" / "apply.py")
        self.genmod = self.apply.load_genmod()
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp))
        self.home = self.tmp / "home"
        self.home.mkdir()

    def write(self, relpath, text):
        path = self.home / relpath
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def write_json(self, relpath, data):
        return self.write(relpath, json.dumps(data, indent=2) + "\n")


SERVERS = {
    "alpha": {
        "clients": ["claude-code", "codex"],
        "config": {"type": "stdio", "command": "alpha-mcp", "args": ["--x"]},
    },
    "beta": {
        "clients": ["cursor", "claude-code"],
        "config": {"url": "https://example.com/mcp",
                   "headers": {"api-key": "${DEMO_KEY}"}},
    },
}
ENV = {"DEMO_KEY": "secret-value-123"}


class McpPlanTest(ApplyTestCase):
    def plan(self, servers=SERVERS, env=ENV):
        return self.apply.plan_mcps(self.genmod, servers, env, self.home)

    def desired(self, name, client, servers=SERVERS, env=ENV):
        return self.apply.desired_mcp(self.genmod, name, servers[name], client, env)

    def test_states(self):
        self.write_json(".claude.json", {"mcpServers": {
            "alpha": self.desired("alpha", "claude-code"),   # in sync
            "stray": {"command": "stray-mcp"},               # not in canonical
        }})                                                  # beta -> missing
        self.write(".codex/config.toml",
                   '[mcp_servers.alpha]\ncommand = "alpha-mcp"\nargs = ["--y"]\n')
        self.write_json(".cursor/mcp.json", {"mcpServers": {
            "beta": self.desired("beta", "cursor"),          # in sync
            "alpha": {"command": "alpha-mcp"},               # cursor not targeted
        }})

        items, live_all = self.plan()
        A = self.apply
        self.assertEqual(items["alpha"]["claude-code"]["state"], A.IN_SYNC)
        self.assertEqual(items["beta"]["claude-code"]["state"], A.MISSING)
        self.assertEqual(items["stray"]["claude-code"]["state"], A.ADDED)
        self.assertEqual(items["alpha"]["codex"]["state"], A.MODIFIED)
        self.assertEqual(items["beta"]["cursor"]["state"], A.IN_SYNC)
        self.assertEqual(items["alpha"]["cursor"]["state"], A.UNTARGETED)

    def test_app_managed_servers_are_ignored(self):
        self.write(".codex/config.toml", "\n".join([
            '[mcp_servers.node_repl]',
            'command = "node"',
            '[mcp_servers.computer-use]',
            'command = "computer-use"',
            '[mcp_servers.openaiDeveloperDocs]',
            'url = "https://developers.openai.com/mcp"',
        ]))
        items, _ = self.plan(servers={})
        for name in ("node_repl", "computer-use", "openaiDeveloperDocs"):
            self.assertNotIn(name, items)

    def test_secret_substitution_and_masking(self):
        desired = self.desired("beta", "claude-code")
        self.assertEqual(desired["headers"]["api-key"], ENV["DEMO_KEY"])
        secret_map = self.apply.build_secret_map(ENV)
        masked = self.apply.reverse_substitute(desired, secret_map)
        self.assertEqual(masked["headers"]["api-key"], "${DEMO_KEY}")

    def test_codex_toml_roundtrip(self):
        final = {"alpha": {"command": "alpha-mcp", "args": ["--x"],
                           "env": {"K": "v"}}}
        text = self.apply.codex_toml_section(final, self.genmod)
        parsed = tomllib.loads(text)["mcp_servers"]["alpha"]
        self.assertEqual(parsed, final["alpha"])

    def test_codex_command_override_replaces_base_http_transport(self):
        entry = {
            "clients": ["codex"],
            "config": {
                "type": "http",
                "url": "https://example.com/mcp",
                "headers": {"api-key": "secret"},
            },
            "codex": {"command": "proxy", "args": ["https://example.com/mcp"]},
        }

        desired = self.apply.desired_mcp(
            self.genmod, "remote", entry, "codex", {}
        )

        self.assertEqual(
            desired,
            {"command": "proxy", "args": ["https://example.com/mcp"]},
        )

    def test_header_files_keep_secret_out_of_args_and_track_drift(self):
        servers = {"remote": {
            "clients": ["claude-desktop"],
            "header_files": {"${HOME}/h/remote": {"api-key": "${DEMO_KEY}"}},
            "claude-desktop": {"command": "npx", "args": [
                "mcp-remote", "--header-file", "${HOME}/h/remote"]},
        }}
        env = {**ENV, "HOME": str(self.home)}
        desired = self.apply.desired_mcp(
            self.genmod, "remote", servers["remote"], "claude-desktop", env)
        self.assertNotIn(ENV["DEMO_KEY"], json.dumps(desired))

        drift = self.apply.plan_header_files(self.genmod, servers, env)
        path = self.home / "h/remote"
        self.assertEqual(drift, {path: "api-key: secret-value-123\n"})
        self.apply.write_header_files(drift, self.home, "stamp")
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.apply.plan_header_files(self.genmod, servers, env), {})

    def test_codex_write_preserves_app_managed_http_transport(self):
        path = self.write(
            ".codex/config.toml",
            'model = "gpt-5"\n\n'
            '[mcp_servers.openaiDeveloperDocs]\n'
            'url = "https://developers.openai.com/mcp"\n'
            'http_headers = { "X-Client" = "codex" }\n',
        )
        live = {client: {} for client in self.apply.MCP_CLIENTS}
        live["codex"] = self.apply.read_live_mcps("codex", path)
        final = {client: dict(servers) for client, servers in live.items()}
        final["codex"]["elasticsearch"] = {
            "command": "uv",
            "args": ["--directory", "/code/ES-MCP", "run", "es-mcp"],
        }

        changed = self.apply.write_mcp_configs(
            final, live, self.home, self.genmod, "20260806-000001"
        )

        parsed = tomllib.loads(path.read_text())["mcp_servers"]
        self.assertEqual(changed, ["codex"])
        self.assertEqual(
            parsed["openaiDeveloperDocs"]["url"],
            "https://developers.openai.com/mcp",
        )
        self.assertEqual(
            parsed["openaiDeveloperDocs"]["http_headers"],
            {"X-Client": "codex"},
        )
        self.assertEqual(parsed["elasticsearch"]["command"], "uv")

    def test_antigravity_drops_type_and_handles_empty_config(self):
        servers = {
            "remote": {
                "clients": ["antigravity"],
                "config": {
                    "type": "http",
                    "url": "https://example.com/mcp",
                    "headers": {"Authorization": "Bearer ${DEMO_KEY}"},
                },
            },
            "local": {
                "clients": ["antigravity"],
                "config": {
                    "type": "stdio",
                    "command": "node",
                    "args": ["server.js"],
                    "env": {"KEY": "${DEMO_KEY}"},
                },
            },
        }
        self.write(".gemini/config/mcp_config.json", "")
        items, live_all = self.plan(servers=servers)
        self.assertEqual(live_all["antigravity"], {})
        self.assertEqual(items["remote"]["antigravity"]["state"], self.apply.MISSING)
        self.assertEqual(
            items["remote"]["antigravity"]["desired"],
            {"url": "https://example.com/mcp",
             "headers": {"Authorization": "Bearer secret-value-123"}},
        )
        self.assertEqual(
            items["local"]["antigravity"]["desired"],
            {"command": "node", "args": ["server.js"],
             "env": {"KEY": "secret-value-123"}},
        )

    def test_antigravity_write_preserves_extra_keys_and_sets_private_mode(self):
        path = self.write(".gemini/config/mcp_config.json", "")
        live = {client: {} for client in self.apply.MCP_CLIENTS}
        final = {client: {} for client in self.apply.MCP_CLIENTS}
        final["antigravity"] = {"local": {"command": "node", "args": ["index.js"]}}

        changed = self.apply.write_mcp_configs(
            final, live, self.home, self.genmod, "20261121-000001")
        self.assertEqual(changed, ["antigravity"])
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(json.loads(path.read_text()), {"mcpServers": final["antigravity"]})

        path.write_text(json.dumps({"extra": True, "mcpServers": final["antigravity"]}))
        live["antigravity"] = dict(final["antigravity"])
        final["antigravity"]["remote"] = {"url": "https://example.com/mcp"}
        self.apply.write_mcp_configs(final, live, self.home, self.genmod, "20261121-000002")
        saved = json.loads(path.read_text())
        self.assertTrue(saved["extra"])
        self.assertIn("remote", saved["mcpServers"])

    def test_codex_rewrites_keep_one_managed_marker(self):
        marker = "# Managed by ~/Agents/Config/scripts/apply.py"
        path = self.write(".codex/config.toml", 'model = "m"\n')
        live = {client: {} for client in self.apply.MCP_CLIENTS}
        final = {client: {} for client in self.apply.MCP_CLIENTS}
        final["codex"] = {"local": {"command": "node"}}
        self.apply.write_mcp_configs(final, live, self.home, self.genmod, "20261221-000001")

        # The Codex app appends its own tables after ours between runs.
        path.write_text(path.read_text() + '\n[permissions.dev]\nextends = ":workspace"\n')
        live["codex"] = dict(final["codex"])
        final["codex"]["remote"] = {"url": "https://example.com/mcp"}
        self.apply.write_mcp_configs(final, live, self.home, self.genmod, "20261221-000002")

        content = path.read_text()
        self.assertEqual(content.count(marker), 1)
        self.assertLess(content.index("[permissions.dev]"), content.index(marker))
        self.assertLess(content.index(marker), content.index("[mcp_servers.local]"))

    def test_t3_antigravity_mcp_links_existing_profiles_safely(self):
        canonical = self.write_json(
            ".gemini/config/mcp_config.json",
            {"mcpServers": {"local": {"command": "node"}}},
        )
        p_empty = self.write(
            ".t3/userdata/providers/antigravity/aaaa/config/mcp_config.json", "")
        p_missing = self.home / ".t3/userdata/providers/antigravity/bbbb/config/mcp_config.json"
        p_missing.parent.mkdir(parents=True)
        p_custom = self.write_json(
            ".t3/userdata/providers/antigravity/cccc/config/mcp_config.json",
            {"mcpServers": {"custom": {"command": "custom"}}},
        )
        p_foreign_target = self.write("elsewhere.json", "{}")
        p_foreign = self.home / ".t3/userdata/providers/antigravity/dddd/config/mcp_config.json"
        p_foreign.parent.mkdir(parents=True)
        p_foreign.symlink_to(p_foreign_target)

        links, conflicts = self.apply.plan_antigravity_t3_mcp_links(self.home)
        self.assertEqual(links, [p_empty, p_missing])
        self.assertEqual([c[0] for c in conflicts], [p_custom, p_foreign])

        linked = self.apply.write_antigravity_t3_mcp_links(links, self.home, "20261121-000003")
        self.assertEqual(linked, [p_empty, p_missing])
        self.assertTrue(p_empty.is_symlink())
        self.assertEqual(p_empty.resolve(), canonical.resolve())
        self.assertTrue(p_missing.is_symlink())
        self.assertEqual(p_missing.resolve(), canonical.resolve())
        # custom and foreign were left untouched
        self.assertFalse(p_custom.is_symlink())
        self.assertEqual(p_foreign.resolve(), p_foreign_target.resolve())
        # re-planning sees linked profiles as in sync
        links_after, conflicts_after = self.apply.plan_antigravity_t3_mcp_links(self.home)
        self.assertEqual(links_after, [])
        self.assertEqual([c[0] for c in conflicts_after], [p_custom, p_foreign])


class SharedCommandTest(ApplyTestCase):
    def test_on_demand_commands_remain_available_without_automatic_invocation(self):
        profiles = self.apply.load_profiles()
        targets = self.apply.load_skill_targets(profiles)
        profile = dict(profiles["mac-admin"], name="mac-admin")
        _, skills = self.apply.plan_skills(self.home, targets, profile)
        for name in ("grill-me", "grill-with-docs", "wayfinder", "zoom-out",
                     "show-me-your-work", "wizard"):
            with self.subTest(name=name):
                self.assertIn("codex", self.apply.skill_clients(name, targets, profile))
                view = self.apply.codex_skill_overrides(skills[name])
                self.assertIn(b"allow_implicit_invocation: false", view[Path("agents/openai.yaml")])


class SkillPlanTest(ApplyTestCase):
    def setUp(self):
        super().setUp()
        self.canonical = self.tmp / "canonical-skills"
        (self.canonical / "demo").mkdir(parents=True)
        (self.canonical / "demo" / "SKILL.md").write_text("demo\n")
        self.apply.CANONICAL_SKILLS = self.canonical

    def test_states(self):
        A = self.apply
        link = self.home / ".claude/skills/demo"
        link.parent.mkdir(parents=True)
        link.symlink_to(self.canonical / "demo")            # in sync

        copy = self.home / ".codex/skills/demo"             # unlinked, identical
        copy.mkdir(parents=True)
        (copy / "SKILL.md").write_text("demo\n")

        foreign = self.home / ".cursor/skills/demo"         # foreign symlink
        foreign.parent.mkdir(parents=True)
        foreign.symlink_to(self.tmp)

        extra = self.home / ".claude/skills/extra"          # live-only skill
        extra.mkdir()
        (extra / "SKILL.md").write_text("extra\n")

        orphaned = self.home / ".agents/skills/removed"     # deleted canonical skill
        orphaned.parent.mkdir(parents=True)
        orphaned.symlink_to(self.canonical / "removed")

        profile = {"name": "test", "skills": "default-allow"}
        items, canonical = self.apply.plan_skills(self.home, {}, profile)
        self.assertIn("demo", canonical)
        demo = items["demo"]
        self.assertEqual(demo["claude-code"]["state"], A.IN_SYNC)
        self.assertEqual(demo["codex"]["state"], A.UNLINKED)
        self.assertTrue(demo["codex"]["identical"])
        self.assertEqual(demo["cursor"]["state"], A.FOREIGN)
        self.assertEqual(demo["agents"]["state"], A.MISSING)
        self.assertEqual(items["extra"]["claude-code"]["state"], A.ADDED)
        self.assertEqual(items["removed"]["agents"]["state"], A.ORPHANED)

    def test_codex_canonical_link_needs_generated_view_migration(self):
        link = self.home / ".codex/skills/demo"
        link.parent.mkdir(parents=True)
        link.symlink_to(self.canonical / "demo")

        targets = {"demo": {"clients": ["codex"]}}
        items, _ = self.apply.plan_skills(
            self.home, targets, {"name": "test", "skills": "default-allow"}
        )

        self.assertEqual(items["demo"]["codex"]["state"], self.apply.MIGRATE)

    def test_codex_generated_view_translates_explicit_invocation_policy(self):
        skill = self.canonical / "demo"
        (skill / "SKILL.md").write_text(
            "---\n"
            "name: demo\n"
            "description: Demo skill.\n"
            "disable-model-invocation: true\n"
            "argument-hint: A value\n"
            "---\n\n"
            "# Demo\n"
        )
        script = skill / "scripts/run.sh"
        script.parent.mkdir()
        script.write_text("#!/bin/sh\n")
        script.chmod(0o755)
        target = self.home / ".codex/skills/demo"

        applied = self.apply.apply_skill_ops([
            ("link", "demo", "codex", skill, target),
        ], self.home, "20260820-000001")

        generated = self.apply.codex_generated_skills_dir(self.home) / "demo"
        self.assertEqual(applied, [("link", "demo", "codex")])
        self.assertTrue(target.is_symlink())
        self.assertEqual(target.resolve(), generated.resolve())
        self.assertNotEqual(target.resolve(), skill.resolve())
        self.assertNotIn("disable-model-invocation", (generated / "SKILL.md").read_text())
        self.assertNotIn("argument-hint", (generated / "SKILL.md").read_text())
        self.assertIn(
            "allow_implicit_invocation: false",
            (generated / "agents/openai.yaml").read_text(),
        )
        self.assertIn("disable-model-invocation", (skill / "SKILL.md").read_text())
        self.assertTrue((generated / "scripts/run.sh").stat().st_mode & 0o100)

        targets = {"demo": {"clients": ["codex"]}}
        profile = {"name": "test", "skills": "default-allow"}
        items, _ = self.apply.plan_skills(self.home, targets, profile)
        self.assertNotIn("demo", items)

        (skill / "SKILL.md").write_text(
            (skill / "SKILL.md").read_text() + "\nChanged.\n"
        )
        items, _ = self.apply.plan_skills(self.home, targets, profile)
        self.assertEqual(items["demo"]["codex"]["state"], self.apply.MODIFIED)

        applied = self.apply.apply_skill_ops([
            ("link", "demo", "codex", skill, target),
        ], self.home, "20260820-000002")
        self.assertEqual(applied, [("link", "demo", "codex")])
        self.assertIn("Changed.", (generated / "SKILL.md").read_text())
        items, _ = self.apply.plan_skills(self.home, targets, profile)
        self.assertNotIn("demo", items)

    def test_codex_false_invocation_flag_is_removed_without_policy(self):
        skill = self.canonical / "demo"
        (skill / "SKILL.md").write_text(
            "---\n"
            "name: demo\n"
            "description: Demo skill.\n"
            "disable-model-invocation: false\n"
            "---\n"
        )

        overrides = self.apply.codex_skill_overrides(skill)

        self.assertNotIn(
            "disable-model-invocation",
            overrides[Path("SKILL.md")].decode(),
        )
        self.assertNotIn(Path("agents/openai.yaml"), overrides)

    def test_codex_invalid_invocation_flag_stops_generation(self):
        skill = self.canonical / "demo"
        (skill / "SKILL.md").write_text(
            "---\n"
            "name: demo\n"
            "description: Demo skill.\n"
            "disable-model-invocation: maybe\n"
            "---\n"
        )

        with self.assertRaises(SystemExit):
            self.apply.codex_skill_overrides(skill)

    def test_codex_unknown_frontmatter_stops_generation(self):
        skill = self.canonical / "demo"
        (skill / "SKILL.md").write_text(
            "---\n"
            "name: demo\n"
            "description: Demo skill.\n"
            "unknown-provider-field: value\n"
            "---\n"
        )

        with self.assertRaises(SystemExit):
            self.apply.codex_skill_overrides(skill)

    def test_codex_remove_deletes_link_and_generated_view(self):
        skill = self.canonical / "demo"
        target = self.home / ".codex/skills/demo"
        self.apply.apply_skill_ops([
            ("link", "demo", "codex", skill, target),
        ], self.home, "20260820-000001")
        generated = self.apply.codex_generated_skills_dir(self.home) / "demo"

        applied = self.apply.apply_skill_ops([
            ("remove", "demo", "codex", None, target),
        ], self.home, "20260820-000002")

        self.assertEqual(applied, [("remove", "demo", "codex")])
        self.assertFalse(target.exists())
        self.assertFalse(target.is_symlink())
        self.assertFalse(generated.exists())

    def test_codex_policy_merge_preserves_existing_interface(self):
        content = (
            "interface:\n"
            "  display_name: \"Demo\"\n\n"
            "policy:\n"
            "  allow_implicit_invocation: true\n"
        )

        transformed = self.apply.codex_disable_implicit_invocation(content)

        self.assertIn('display_name: "Demo"', transformed)
        self.assertIn("allow_implicit_invocation: false", transformed)
        self.assertNotIn("allow_implicit_invocation: true", transformed)

    def test_codex_empty_inline_policy_becomes_one_policy_block(self):
        transformed = self.apply.codex_disable_implicit_invocation("policy: {}\n")

        self.assertEqual(
            transformed,
            "policy:\n  allow_implicit_invocation: false\n",
        )

    def test_codex_nonempty_inline_policy_stops_generation(self):
        with self.assertRaises(SystemExit):
            self.apply.codex_disable_implicit_invocation(
                "policy: {allow_implicit_invocation: true}\n"
            )

    def test_codex_generation_does_not_write_through_metadata_symlinks(self):
        skill = self.canonical / "demo"
        external_skill = self.tmp / "external-SKILL.md"
        external_skill.write_text(
            "---\n"
            "name: demo\n"
            "description: Demo skill.\n"
            "disable-model-invocation: true\n"
            "---\n"
        )
        (skill / "SKILL.md").unlink()
        (skill / "SKILL.md").symlink_to(external_skill)
        external_openai = self.tmp / "external-openai.yaml"
        external_openai.write_text(
            "interface:\n"
            "  display_name: \"Demo\"\n\n"
            "policy: {}\n"
        )
        (skill / "agents").mkdir()
        (skill / "agents/openai.yaml").symlink_to(external_openai)
        external_script = self.tmp / "external-run.sh"
        external_script.write_text("#!/bin/sh\n")
        (skill / "scripts").mkdir()
        (skill / "scripts/run.sh").symlink_to(external_script)
        original_skill = external_skill.read_text()
        original_openai = external_openai.read_text()
        target = self.home / ".codex/skills/demo"

        self.apply.apply_skill_ops([
            ("link", "demo", "codex", skill, target),
        ], self.home, "20260820-000001")

        generated = self.apply.codex_generated_skills_dir(self.home) / "demo"
        self.assertEqual(external_skill.read_text(), original_skill)
        self.assertEqual(external_openai.read_text(), original_openai)
        self.assertFalse((generated / "SKILL.md").is_symlink())
        self.assertFalse((generated / "agents/openai.yaml").is_symlink())
        self.assertTrue((generated / "scripts/run.sh").is_symlink())
        self.assertNotIn(
            "disable-model-invocation",
            (generated / "SKILL.md").read_text(),
        )
        self.assertEqual(
            (generated / "agents/openai.yaml").read_text().count("policy:"),
            1,
        )

    def test_codex_generation_detaches_symlinked_metadata_parent(self):
        skill = self.canonical / "demo"
        (skill / "SKILL.md").write_text(
            "---\n"
            "name: demo\n"
            "description: Demo skill.\n"
            "disable-model-invocation: true\n"
            "---\n"
        )
        external_agents = self.tmp / "external-agents"
        external_agents.mkdir()
        external_openai = external_agents / "openai.yaml"
        external_openai.write_text("policy: {}\n")
        (skill / "agents").symlink_to(external_agents)
        original_openai = external_openai.read_text()
        target = self.home / ".codex/skills/demo"

        self.apply.apply_skill_ops([
            ("link", "demo", "codex", skill, target),
        ], self.home, "20260820-000001")

        generated = self.apply.codex_generated_skills_dir(self.home) / "demo"
        self.assertEqual(external_openai.read_text(), original_openai)
        self.assertFalse((generated / "agents").is_symlink())
        self.assertEqual(
            (generated / "agents/openai.yaml").read_text(),
            "policy:\n  allow_implicit_invocation: false\n",
        )

    def test_untargeted_skill(self):
        A = self.apply
        link = self.home / ".codex/skills/demo"
        link.parent.mkdir(parents=True)
        link.symlink_to(self.canonical / "demo")
        profile = {"name": "test", "skills": "default-allow"}
        targets = {"demo": {"clients": ["claude-code"]}}
        items, _ = self.apply.plan_skills(self.home, targets, profile)
        self.assertEqual(items["demo"]["codex"]["state"], A.UNTARGETED)
        self.assertEqual(items["demo"]["claude-code"]["state"], A.MISSING)

    def test_default_deny_only_installs_explicitly_allowed_skills(self):
        (self.canonical / "blocked").mkdir()
        (self.canonical / "blocked" / "SKILL.md").write_text("blocked\n")
        profile = {"name": "devbox-agent", "skills": "default-deny"}
        targets = {
            "demo": {"profiles": ["devbox-agent"]},
            "blocked": {},
        }
        items, _ = self.apply.plan_skills(self.home, targets, profile)
        self.assertIn("demo", items)
        self.assertNotIn("blocked", items)

    def test_profile_without_skill_clients_targets_all_roots(self):
        profile = {"name": "devbox-admin", "skills": "default-allow"}

        items, _ = self.apply.plan_skills(self.home, {"demo": {}}, profile)

        self.assertEqual(set(items["demo"]), set(self.apply.SKILL_AGENTS))

    def test_profile_skill_clients_prevent_duplicate_discovery_roots(self):
        local_only = self.home / ".agents/skills/local-only"
        local_only.mkdir(parents=True)
        (local_only / "SKILL.md").write_text("local\n")
        profile = {
            "name": "mac-admin",
            "skills": "default-allow",
            "skill_clients": ["claude-code", "codex", "cursor"],
        }

        items, _ = self.apply.plan_skills(self.home, {"demo": {}}, profile)

        self.assertNotIn("agents", items["demo"])
        self.assertNotIn("local-only", items)
        self.assertEqual(
            set(items["demo"]),
            {"claude-code", "codex", "cursor"},
        )

    def test_profile_skill_clients_mark_generic_root_duplicate_untargeted(self):
        link = self.home / ".agents/skills/demo"
        link.parent.mkdir(parents=True)
        link.symlink_to(self.canonical / "demo")
        for relpath in (".claude/skills/demo", ".cursor/skills/demo"):
            provider_link = self.home / relpath
            provider_link.parent.mkdir(parents=True)
            provider_link.symlink_to(self.canonical / "demo")
        codex_link = self.home / ".codex/skills/demo"
        self.apply.apply_skill_ops([
            ("link", "demo", "codex", self.canonical / "demo", codex_link),
        ], self.home, "20260820-000001")
        profile = {
            "name": "mac-admin",
            "skills": "default-allow",
            "skill_clients": ["claude-code", "codex", "cursor"],
        }

        items, _ = self.apply.plan_skills(self.home, {"demo": {}}, profile)

        self.assertEqual(items["demo"]["agents"]["state"], self.apply.UNTARGETED)
        self.assertTrue(items["demo"]["agents"]["profile_excluded"])

        self.apply.ask = lambda *_args, **_kwargs: "o"
        ops, new_targets, skipped = self.apply.reconcile_skills(
            items,
            {"demo": self.canonical / "demo"},
            {"demo": {}},
            self.home,
            profile,
        )
        self.assertEqual(
            ops,
            [("remove", "demo", "agents", None, link)],
        )
        self.assertEqual(new_targets, {"demo": {}})
        self.assertEqual(skipped, [])

    def test_explicit_skill_clients_are_limited_by_profile(self):
        profile = {
            "name": "devbox-agent",
            "skills": "default-allow",
            "skill_clients": ["agents"],
        }
        targets = {"demo": {"clients": ["agents", "codex"]}}

        items, _ = self.apply.plan_skills(self.home, targets, profile)

        self.assertEqual(set(items["demo"]), {"agents"})

    def test_import_all_targets_only_active_profile_clients(self):
        added = self.home / ".claude/skills/added"
        added.mkdir(parents=True)
        (added / "SKILL.md").write_text("added\n")
        profile = {
            "name": "mac-admin",
            "skills": "default-allow",
            "skill_clients": ["claude-code", "codex", "cursor"],
        }
        items, canonical = self.apply.plan_skills(self.home, {}, profile)
        self.apply.ask = lambda *_args, **_kwargs: "k"

        ops, new_targets, skipped = self.apply.reconcile_skills(
            items, canonical, {}, self.home, profile
        )

        linked_clients = {
            agent for action, _name, agent, _src, _dest in ops
            if action == "link"
        }
        self.assertEqual(linked_clients, {"claude-code", "codex", "cursor"})
        self.assertEqual(
            new_targets["added"]["clients"],
            ["claude-code", "codex", "cursor"],
        )
        self.assertEqual(skipped, [])

    def test_missing_keep_preserves_clients_excluded_by_profile(self):
        profile = {
            "name": "mac-admin",
            "skills": "default-allow",
            "skill_clients": ["claude-code", "codex", "cursor"],
        }
        items = {"demo": {"cursor": {"state": self.apply.MISSING}}}
        targets = {"demo": {}}
        self.apply.ask = lambda *_args, **_kwargs: "k"

        ops, new_targets, skipped = self.apply.reconcile_skills(
            items,
            {"demo": self.canonical / "demo"},
            targets,
            self.home,
            profile,
        )

        self.assertEqual(ops, [])
        self.assertEqual(
            new_targets["demo"]["clients"],
            ["agents", "claude-code", "codex", "antigravity"],
        )
        self.assertEqual(skipped, [])

    def test_skill_manifest_profiles_are_validated_and_preserved(self):
        manifest = self.tmp / "skills.json"
        manifest.write_text(json.dumps({"version": 1, "skills": {
            "demo": {"clients": ["codex"], "profiles": ["devbox-agent"]}
        }}))
        self.apply.SKILLS_MANIFEST = manifest
        targets = self.apply.load_skill_targets({"devbox-agent": {}})
        self.assertEqual(targets["demo"]["profiles"], ["devbox-agent"])
        self.apply.write_skill_targets(targets)
        saved = json.loads(manifest.read_text())["skills"]["demo"]
        self.assertEqual(saved["profiles"], ["devbox-agent"])

        manifest.write_text(json.dumps({"version": 1, "skills": {
            "demo": {"profiles": ["unknown"]}
        }}))
        with self.assertRaises(SystemExit):
            self.apply.load_skill_targets({"devbox-agent": {}})


BASE = "# Base\n\nShared rules.\n"
EXTRA = "# Claude extras\n\nModel table.\n"


class InstructionsPlanTest(ApplyTestCase):
    PROFILE = {"name": "test", "fragments": ["base.md"]}

    def setUp(self):
        super().setUp()
        self.instr = self.tmp / "Instructions"
        (self.instr / "fragments").mkdir(parents=True)
        (self.instr / "providers").mkdir()
        (self.instr / "fragments" / "base.md").write_text(BASE)
        (self.instr / "providers" / "claude-code.md").write_text(EXTRA)
        self.apply.INSTRUCTIONS_ROOT = self.instr

    def targets(self):
        return {
            "claude-code": {"path": "~/.claude/CLAUDE.md", "legacy": "~/CLAUDE.md",
                            "extra": "providers/claude-code.md"},
            "codex": {"path": "~/.codex/AGENTS.md"},
        }

    def plan(self, targets=None):
        return self.apply.plan_instructions(
            targets or self.targets(), self.home, self.PROFILE, None)

    def rendered(self, *relpaths):
        return self.apply.render_instruction(list(relpaths))[0]

    def test_render_is_fragment_concatenation(self):
        self.assertEqual(self.rendered("fragments/base.md"), BASE)
        self.assertEqual(
            self.rendered("fragments/base.md", "providers/claude-code.md"),
            BASE.rstrip("\n") + "\n\n" + EXTRA)

    def test_states(self):
        A = self.apply
        self.write(".codex/AGENTS.md", self.rendered("fragments/base.md"))
        items = self.plan()
        self.assertEqual(items["codex"]["state"], A.IN_SYNC)
        self.assertEqual(items["claude-code"]["state"], A.MISSING)

        self.write(".claude/CLAUDE.md", "# Base\nedited\n")
        items = self.plan()
        self.assertEqual(items["claude-code"]["state"], A.MODIFIED)

    def test_legacy_path_migration(self):
        A = self.apply
        desired = self.rendered("fragments/base.md", "providers/claude-code.md")
        # only the legacy file exists, content already right -> migrate
        self.write("CLAUDE.md", desired)
        items = self.plan()
        cell = items["claude-code"]
        self.assertEqual(cell["state"], A.MIGRATE)
        self.assertEqual(cell["legacy"], self.home / "CLAUDE.md")

        writes, removals = self.apply.final_instructions(
            items, self.targets(), {}, {"claude-code": "sync"},
            self.home, self.PROFILE, None)
        self.assertIn(("claude-code", self.home / ".claude/CLAUDE.md", desired),
                      writes)
        self.assertEqual(removals, [("claude-code", self.home / "CLAUDE.md")])

    def test_v1_manifest_still_renders_whole_source(self):
        A = self.apply
        (self.instr / "AGENTS.md").write_text("# V1\n")
        targets = {"codex": {"path": "~/.codex/AGENTS.md", "source": "AGENTS.md"}}
        items = self.apply.plan_instructions(targets, self.home, self.PROFILE,
                                             "AGENTS.md")
        self.assertEqual(items["codex"]["state"], A.MISSING)
        self.assertEqual(items["codex"]["desired"], "# V1\n")

    def test_provider_write_detaches_symlink_to_another_provider(self):
        codex = self.write(".codex/AGENTS.md", BASE)
        claude = self.home / ".claude/CLAUDE.md"
        claude.parent.mkdir(parents=True)
        claude.symlink_to(codex)
        desired_claude = BASE.rstrip("\n") + "\n\n" + EXTRA

        self.apply.write_instruction_files([
            ("claude-code", claude, desired_claude),
            ("codex", codex, BASE),
        ], self.home, "20260718-000003")

        self.assertFalse(claude.is_symlink())
        self.assertEqual(claude.read_text(), desired_claude)
        self.assertEqual(codex.read_text(), BASE)

    def test_promote_maps_hunks_to_fragments(self):
        desired, spans = self.apply.render_instruction(
            ["fragments/base.md", "providers/claude-code.md"])
        live = desired.replace("Shared rules.", "Sharper shared rules.") \
                      .replace("Model table.", "Better model table.")
        edits, boundary, blocked = self.apply.map_hunks_to_sources(
            desired.splitlines(), live.splitlines(), spans)
        self.assertFalse(boundary)
        self.assertFalse(blocked)
        self.assertEqual(sorted(edits),
                         ["fragments/base.md", "providers/claude-code.md"])

        overrides = {}
        for relpath, source_edits in edits.items():
            self.apply.apply_source_edits(relpath, source_edits, overrides)
        self.assertIn("Sharper shared rules.", overrides["fragments/base.md"])
        self.assertIn("Better model table.", overrides["providers/claude-code.md"])
        # promote ripple: re-render equals the live edit
        rerendered, _ = self.apply.render_instruction(
            ["fragments/base.md", "providers/claude-code.md"], overrides)
        self.assertEqual(rerendered, live)

    def test_boundary_spanning_edit_blocks_promote(self):
        desired, spans = self.apply.render_instruction(
            ["fragments/base.md", "providers/claude-code.md"])
        live = desired.replace("Shared rules.\n\n# Claude extras", "Merged section")
        _, _, blocked = self.apply.map_hunks_to_sources(
            desired.splitlines(), live.splitlines(), spans)
        self.assertTrue(blocked)


class YamlSubsetTest(ApplyTestCase):
    def test_nested_mappings(self):
        data = self.apply.load_yaml_subset(
            "version: 1\n"
            "default_source: AGENTS.md\n"
            "targets:\n"
            "  claude-code:\n"
            "    path: ~/CLAUDE.md   # comment\n"
            "    source: claude-code.md\n"
            "  codex:\n"
            "    path: ~/.codex/AGENTS.md\n"
        )
        self.assertEqual(data["version"], "1")
        self.assertEqual(data["targets"]["claude-code"]["source"], "claude-code.md")
        self.assertEqual(data["targets"]["codex"]["path"], "~/.codex/AGENTS.md")


PROFILES = {
    "mac-admin": {"platform": "darwin", "mode": "read-write",
                  "fragments": ["base.md"]},
    "devbox-agent": {"platform": "linux", "mode": "read-only",
                     "mcps": "default-deny", "skills": "default-deny",
                     "fragments": ["base.md", "restricted-agent.md"],
                     "preflight": ["not-root"]},
}


class ProfileTest(ApplyTestCase):
    def args(self, *argv):
        return self.apply.parse_args(
            ["plan", "--home", str(self.home), *argv])

    def test_yaml_inline_lists(self):
        data = self.apply.load_yaml_subset(
            "profiles:\n"
            "  mac-admin:\n"
            "    fragments: [base.md, devbox.md]\n"
            "    preflight: []\n")
        entry = data["profiles"]["mac-admin"]
        self.assertEqual(entry["fragments"], ["base.md", "devbox.md"])
        self.assertEqual(entry["preflight"], [])

    def test_explicit_profile_resolves_and_validates_platform(self):
        args = self.args("--profile", "mac-admin", "--platform", "darwin")
        profile = self.apply.resolve_profile(args, PROFILES)
        self.assertEqual(profile["name"], "mac-admin")

        args = self.args("--profile", "mac-admin", "--platform", "linux")
        with self.assertRaises(SystemExit):
            self.apply.resolve_profile(args, PROFILES)

    def test_profile_skill_clients_are_validated(self):
        profiles = {
            "mac-admin": {
                "platform": "darwin",
                "fragments": ["base.md"],
                "skill_clients": ["claude-code", "codex", "cursor"],
            },
        }
        args = self.args("--profile", "mac-admin", "--platform", "darwin")

        profile = self.apply.resolve_profile(args, profiles)
        self.assertEqual(
            profile["skill_clients"],
            ["claude-code", "codex", "cursor"],
        )

        profiles["mac-admin"]["skill_clients"] = ["codex", "agent"]
        with self.assertRaises(SystemExit):
            self.apply.resolve_profile(args, profiles)

        profiles["mac-admin"]["skill_clients"] = "codex"
        with self.assertRaises(SystemExit):
            self.apply.resolve_profile(args, profiles)

    def test_first_run_requires_profile(self):
        with self.assertRaises(SystemExit):
            self.apply.resolve_profile(self.args("--platform", "darwin"), PROFILES)
        with self.assertRaises(SystemExit):
            self.apply.resolve_profile(
                self.args("--profile", "nope", "--platform", "darwin"), PROFILES)

    def test_saved_profile_is_used_when_omitted(self):
        self.apply.save_local_config(self.home, {"profile": "mac-admin"})
        args = self.args("--platform", "darwin")
        profile = self.apply.resolve_profile(args, PROFILES)
        self.assertEqual(profile["name"], "mac-admin")
        config = self.home / ".config/agents-config/config.json"
        self.assertEqual(config.stat().st_mode & 0o777, 0o600)
        self.assertEqual(config.parent.stat().st_mode & 0o777, 0o700)

    def test_repo_profiles_manifest_parses(self):
        profiles = self.apply.load_profiles()
        for name in ("mac-admin", "devbox-admin", "devbox-agent"):
            self.assertIn(name, profiles)
        self.assertEqual(
            profiles["mac-admin"]["skill_clients"],
            ["claude-code", "codex", "cursor", "antigravity"],
        )
        agent = profiles["devbox-agent"]
        self.assertEqual(agent["mode"], "read-only")
        self.assertEqual(agent["mcps"], "default-deny")
        self.assertIn("restricted-agent.md", agent["fragments"])

    def test_unknown_preflight_check_fails(self):
        with self.assertRaises(SystemExit):
            self.apply.run_preflight({"preflight": ["frobnicate"]})
        self.apply.run_preflight({"preflight": ["not-root"]})  # passes as non-root

    def test_read_only_menu_drops_canonical_verbs(self):
        choices = {"p": "promote", "k": "keep", "o": "overwrite", "s": "skip"}
        self.assertEqual(
            list(self.apply.filter_choices(choices, read_only=True)), ["o", "s"])
        self.assertEqual(self.apply.filter_choices(choices, read_only=False), choices)

    def test_unwritable_checkout_forces_read_only(self):
        self.apply.CONFIG_ROOT = self.tmp / "checkout"
        self.apply.CONFIG_ROOT.mkdir()
        self.assertEqual(self.apply.effective_mode({"mode": "read-write"}), "read-write")
        self.apply.CONFIG_ROOT.chmod(0o500)
        try:
            self.assertEqual(self.apply.effective_mode({"mode": "read-write"}),
                             "read-only")
        finally:
            self.apply.CONFIG_ROOT.chmod(0o700)
        self.assertEqual(self.apply.effective_mode({"mode": "read-only"}), "read-only")


class McpScopeTest(ApplyTestCase):
    ADMIN = {"name": "mac-admin", "mcps": "default-allow", "code_root": "~/Code"}
    AGENT = {"name": "devbox-agent", "mcps": "default-deny",
             "code_root": "/srv/code"}

    def partition(self, servers, profile, platform="darwin", env=None):
        return self.apply.partition_servers(
            self.genmod, servers, profile, platform, env or {})

    def test_validation_rejects_unknown_keys_and_hardcoded_paths(self):
        for entry in (
            {"clients": ["codex"], "confg": {}},                    # typo key
            {"clients": ["emacs"]},                                  # bad client
            {"clients": ["codex"], "platforms": ["windows"]},        # bad platform
            {"clients": ["codex"], "profiles": ["nope"]},            # bad profile
            {"clients": ["codex"], "requires": {"binaries": []}},    # bad requires
            {"clients": ["codex"],
             "config": {"command": "/Users/me/bin/tool"}},           # hardcoded
            {"clients": ["codex"],
             "codex": {"args": ["/opt/homebrew/bin/x"]}},            # in override
        ):
            with self.assertRaises(SystemExit):
                self.apply.validate_servers({"bad": entry}, {"mac-admin": {}})
        self.apply.validate_servers({"ok": {
            "clients": ["codex"], "platforms": ["darwin"],
            "profiles": ["mac-admin"], "security": "reads-code",
            "requires": {"executables": ["python3"]},
            "config": {"command": "${HOME}/bin/tool",
                       "args": ["${CODE_ROOT}/repo"]},
        }}, {"mac-admin": {}})

    def test_platform_and_profile_filtering(self):
        servers = {
            "everywhere": {"clients": ["codex"], "config": {"command": "x"}},
            "mac-only": {"clients": ["codex"], "platforms": ["darwin"],
                         "config": {"command": "x"}},
            "agent-ok": {"clients": ["codex"], "profiles": ["devbox-agent"],
                         "config": {"command": "x"}},
        }
        in_scope, out = self.partition(servers, self.ADMIN, "darwin")
        self.assertEqual(sorted(in_scope), ["everywhere", "mac-only"])
        self.assertIn("not enabled for profile mac-admin", out["agent-ok"])

        in_scope, out = self.partition(servers, self.AGENT, "linux")
        self.assertEqual(sorted(in_scope), ["agent-ok"])   # explicit allow-list
        self.assertIn("denies MCPs by default", out["everywhere"])
        self.assertIn("darwin", out["mac-only"])

    def test_requires_filtering(self):
        servers = {"needs": {"clients": ["codex"], "config": {"command": "x"},
                             "requires": {"executables": ["no-such-binary-xyz"]}}}
        _, out = self.partition(servers, self.ADMIN)
        self.assertIn("executable 'no-such-binary-xyz'", out["needs"])

    def test_path_vars_expand_and_reverse_substitute(self):
        env = self.apply.path_vars({}, self.home, self.ADMIN)
        self.assertEqual(env["HOME"], str(self.home))
        self.assertEqual(env["CODE_ROOT"], str(self.home / "Code"))

        entry = {"clients": ["codex"],
                 "config": {"command": "${HOME}/bin/tool",
                            "args": ["${CODE_ROOT}/repo"]}}
        desired = self.apply.desired_mcp(self.genmod, "t", entry, "codex", env)
        self.assertEqual(desired["command"], f"{self.home}/bin/tool")
        self.assertEqual(desired["args"], [f"{self.home}/Code/repo"])

        # promote path: literal paths reverse to portable placeholders,
        # ${CODE_ROOT} winning over its ${HOME} prefix
        secret_map = self.apply.build_secret_map(env)
        masked = self.apply.reverse_substitute(desired, secret_map)
        self.assertEqual(masked["command"], "${HOME}/bin/tool")
        self.assertEqual(masked["args"], ["${CODE_ROOT}/repo"])

    def test_plan_ignores_out_of_scope_live_entries(self):
        self.write_json(".claude.json", {"mcpServers": {
            "mac-only": {"command": "x"},
        }})
        items, _ = self.apply.plan_mcps(self.genmod, {}, {}, self.home,
                                        ignore={"mac-only"})
        self.assertNotIn("mac-only", items)

    def test_linux_plan_never_targets_claude_desktop(self):
        servers = {"tool": {"clients": ["claude-code", "claude-desktop"],
                            "config": {"command": "tool"}}}
        items, live_all = self.apply.plan_mcps(self.genmod, servers, {}, self.home,
                                               platform="linux")
        self.assertNotIn("claude-desktop", live_all)
        self.assertEqual(set(items["tool"]), {"claude-code"})
        items, _ = self.apply.plan_mcps(self.genmod, servers, {}, self.home,
                                        platform="darwin")
        self.assertEqual(set(items["tool"]), {"claude-code", "claude-desktop"})


class StateDirTest(ApplyTestCase):
    def test_backup_lands_in_home_state_dir(self):
        target = self.write(".claude/CLAUDE.md", "live\n")
        self.apply.backup(target, self.home, "20260718-000000")
        dest = (self.home / ".local/state/agents-config/backups/20260718-000000"
                / str(target).lstrip("/"))
        self.assertEqual(dest.read_text(), "live\n")
        self.assertEqual(dest.stat().st_mode & 0o777, 0o600)
        backups = self.home / ".local/state/agents-config/backups"
        self.assertEqual(backups.stat().st_mode & 0o777, 0o700)

    def test_backing_up_a_symlink_does_not_chmod_its_target(self):
        canonical = self.tmp / "canonical"
        canonical.write_text("skill\n")
        canonical.chmod(0o644)
        link = self.home / ".codex/skills/demo"
        link.parent.mkdir(parents=True)
        link.symlink_to(canonical)
        self.apply.backup(link, self.home, "20260718-000002")
        self.assertEqual(canonical.stat().st_mode & 0o777, 0o644)

    def test_new_mcp_configs_are_private(self):
        final = {client: {} for client in self.apply.MCP_CLIENTS}
        live = {client: {} for client in self.apply.MCP_CLIENTS}
        final["codex"] = {"demo": {"command": "demo"}}
        changed = self.apply.write_mcp_configs(
            final, live, self.home, self.genmod, "20260718-000001")
        path = self.home / ".codex/config.toml"
        self.assertEqual(changed, ["codex"])
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(path.parent.stat().st_mode & 0o777, 0o700)


class GeneratorSecurityTest(ApplyTestCase):
    def test_load_env_never_changes_permissions(self):
        env_path = self.write(".config/agents-config/mcp.env", "TOKEN=value\n")
        env_path.chmod(0o644)
        self.genmod.ENV_PATH = env_path
        self.genmod.LEGACY_ENV_PATH = self.tmp / "missing"
        self.genmod.load_env()
        self.assertEqual(env_path.stat().st_mode & 0o777, 0o644)
        with self.assertRaises(SystemExit):
            self.genmod.load_env(strict_permissions=True)
        self.assertEqual(env_path.stat().st_mode & 0o777, 0o644)

    def test_group_read_only_env_is_allowed_for_shared_devbox_secrets(self):
        env_path = self.write("shared/mcp.env", "TOKEN=value\n")
        env_path.chmod(0o640)
        self.genmod.ENV_PATH = env_path
        self.genmod.LEGACY_ENV_PATH = self.tmp / "missing"
        env = self.genmod.load_env(strict_permissions=True)
        self.assertEqual(env["TOKEN"], "value")
        self.assertEqual(env["MCP_ENV_PATH"], str(env_path))
        self.assertEqual(env_path.stat().st_mode & 0o777, 0o640)

    def test_generated_output_defaults_to_user_state(self):
        output = self.genmod.generated_dir(self.home)
        self.assertEqual(
            output,
            self.home / ".local/state/agents-config/generated",
        )
        self.assertFalse(str(output).startswith(str(self.genmod.ROOT)))


class CliTest(ApplyTestCase):
    def test_plan_subcommand_and_flag(self):
        self.assertTrue(self.apply.parse_args(["plan"]).plan)
        self.assertTrue(self.apply.parse_args(["--plan"]).plan)
        self.assertFalse(self.apply.parse_args([]).plan)
        self.assertFalse(self.apply.parse_args(["apply"]).plan)

    def test_instruction_only_plan_does_not_touch_mcp_env(self):
        env_path = self.write(".config/agents-config/mcp.env", "TOKEN=value\n")
        env_path.chmod(0o644)
        before = env_path.stat().st_mode & 0o777
        env = dict(os.environ, HOME=str(self.home))
        subprocess.run([
            str(REPO / "scripts" / "agents-config"),
            "plan", "--only", "instructions", "--profile", "mac-admin",
            "--home", str(self.home), "--platform", "darwin",
        ], cwd=REPO, env=env, check=True, capture_output=True, text=True)
        self.assertEqual(env_path.stat().st_mode & 0o777, before)

    def test_installed_launcher_symlink_resolves_apply_script(self):
        launcher = self.tmp / "bin" / "agents-config"
        launcher.parent.mkdir()
        launcher.symlink_to(REPO / "scripts" / "agents-config")
        result = subprocess.run(
            [str(launcher), "--help"], cwd=REPO,
            check=True, capture_output=True, text=True)
        self.assertIn("Reconciling apply", result.stdout)


class SyncDecisionTest(ApplyTestCase):
    """apply --sync overwrites only drift whose live side still equals the
    last recorded render; anything else is skipped with a reason."""

    def records(self, domain, item, provider, value):
        return {domain: {item: {provider: value}}}

    def test_mcp_canonical_drift_overwrites_and_live_edit_skips(self):
        A = self.apply
        old = {"command": "alpha-mcp", "args": ["--old"]}
        items = {"alpha": {
            "claude-code": {"state": A.MODIFIED, "live": old, "desired": {}},
            "codex": {"state": A.MODIFIED, "live": {"command": "hand-edited"},
                      "desired": {}},
        }}
        records = {"mcps": {"alpha": {
            "claude-code": A.mcp_fingerprint(old),
            "codex": A.mcp_fingerprint(old),
        }}}
        resolutions, skipped = A.sync_mcps(items, records)
        self.assertEqual(resolutions, {("alpha", "claude-code"): "sync"})
        self.assertEqual(skipped, [("alpha", ["codex"], A.MODIFIED,
                                    "live edited since last apply")])

    def test_mcp_without_record_is_skipped(self):
        A = self.apply
        items = {"alpha": {"cursor": {"state": A.MODIFIED, "live": {"x": 1},
                                      "desired": {}}}}
        resolutions, skipped = A.sync_mcps(items, {})
        self.assertEqual(resolutions, {})
        self.assertEqual(skipped[0][3], "no previous render recorded")

    def test_mcp_missing_is_added_unless_it_was_rendered_before(self):
        A = self.apply
        items = {"new": {"cursor": {"state": A.MISSING, "live": None, "desired": {}}},
                 "gone": {"cursor": {"state": A.MISSING, "live": None, "desired": {}}}}
        records = self.records("mcps", "gone", "cursor", "abc")
        resolutions, skipped = A.sync_mcps(items, records)
        self.assertEqual(resolutions, {("new", "cursor"): "sync"})
        self.assertEqual(skipped, [("gone", ["cursor"], A.MISSING,
                                    "deleted live since last apply")])

    def test_mcp_dropped_from_canonical_is_removed_only_when_unedited(self):
        A = self.apply
        live = {"command": "old"}
        items = {"old": {
            "cursor": {"state": A.ADDED, "live": live, "desired": None},
            "codex": {"state": A.ADDED, "live": live, "desired": None},
        }}
        records = self.records("mcps", "old", "cursor", A.mcp_fingerprint(live))
        resolutions, skipped = A.sync_mcps(items, records)
        self.assertEqual(resolutions, {("old", "cursor"): "remove"})
        self.assertEqual([s[1] for s in skipped], [["codex"]])

    def test_instruction_decisions(self):
        A = self.apply
        items = {
            "codex": {"state": A.MODIFIED, "live": "old render\n", "legacy": None},
            "cursor": {"state": A.MODIFIED, "live": "hand edit\n", "legacy": None},
            "claude-code": {"state": A.MIGRATE, "live": "x\n",
                            "legacy": self.home / "CLAUDE.md"},
            "new": {"state": A.MISSING, "live": None, "legacy": None},
            "synced": {"state": A.IN_SYNC, "live": "x\n", "legacy": None},
        }
        records = {"instructions": {
            "codex": {"file": A.fingerprint("old render\n")},
            "cursor": {"file": A.fingerprint("old render\n")},
        }}
        resolutions, skipped = A.sync_instructions(items, records)
        self.assertEqual(resolutions, {"codex": "sync", "new": "sync"})
        self.assertEqual({s[1][0]: s[3] for s in skipped}, {
            "cursor": "live edited since last apply",
            "claude-code": "legacy path needs an interactive migrate",
        })

    def test_skill_decisions(self):
        A = self.apply
        canonical = self.tmp / "canonical-skills"
        (canonical / "demo").mkdir(parents=True)
        (canonical / "demo" / "SKILL.md").write_text("demo\n")
        A.CANONICAL_SKILLS = canonical
        generated = A.codex_generated_skills_dir(self.home) / "demo"
        generated.mkdir(parents=True)
        (generated / "SKILL.md").write_text("old render\n")
        orphan = self.home / ".claude/skills/removed"
        orphan.parent.mkdir(parents=True)
        orphan.symlink_to(canonical / "removed")
        items = {
            "demo": {
                "codex": {"state": A.MODIFIED},
                "agents": {"state": A.MISSING},
                "cursor": {"state": A.UNLINKED, "identical": False},
            },
            "removed": {"claude-code": {"state": A.ORPHANED}},
        }
        records = {"skills": {
            "demo": {"codex": A.dir_digest(generated)},
            "removed": {"claude-code": "link"},
        }}
        ops, skipped = A.sync_skills(items, {"demo": canonical / "demo"},
                                     self.home, records)
        self.assertEqual([(op[0], op[1], op[2]) for op in ops], [
            ("link", "demo", "codex"), ("link", "demo", "agents"),
            ("remove", "removed", "claude-code")])
        self.assertEqual(skipped, [("demo", ["cursor"], A.UNLINKED,
                                    "needs an interactive decision")])

        (generated / "SKILL.md").write_text("edited in place\n")
        ops, skipped = A.sync_skills({"demo": {"codex": {"state": A.MODIFIED}}},
                                     {"demo": canonical / "demo"}, self.home, records)
        self.assertEqual(ops, [])
        self.assertEqual(skipped[0][3], "live edited since last apply")

    def test_merge_keeps_drifted_records_and_drops_vanished_cells(self):
        A = self.apply
        records = {"mcps": {"a": {"cursor": "old-a"}, "gone": {"cursor": "x"},
                            "b": {"codex": "old-b"}},
                   "skills": {"s": {"codex": "keep-me"}}}
        renders = {"mcps": {"a": {"cursor": "new-a"}}, "skills": {},
                   "instructions": {}}
        drifted = {"mcps": {("b", "codex")}, "skills": set(),
                   "instructions": set()}
        merged = A.merge_renders(records, ["mcps"], renders, drifted)
        self.assertEqual(merged["mcps"], {"a": {"cursor": "new-a"},
                                          "b": {"codex": "old-b"}})
        self.assertEqual(merged["skills"], records["skills"])  # out of scope

    def test_sync_cannot_combine_with_plan(self):
        with self.assertRaises(SystemExit):
            self.apply.parse_args(["plan", "--sync"])


class SyncApplyTest(ApplyTestCase):
    """End to end through the launcher with stdin closed: no prompt may fire."""

    def run_sync(self, *extra):
        env = dict(os.environ, HOME=str(self.home))
        return subprocess.run([
            str(REPO / "scripts" / "agents-config"), "apply", "--sync",
            "--only", "instructions", "--profile", "mac-admin",
            "--home", str(self.home), "--platform", "darwin", *extra,
        ], cwd=REPO, env=env, stdin=subprocess.DEVNULL, check=True,
            capture_output=True, text=True)

    def test_sync_writes_new_overwrites_canonical_drift_and_reports_live_edits(self):
        self.run_sync()  # fresh home: every file is new, so all are written
        codex = self.home / ".codex/AGENTS.md"
        cursor = self.home / "AGENTS.md"
        rendered = codex.read_text()
        self.assertTrue(cursor.exists())

        # codex: pretend canonical moved on since the last render
        old_render = "previous canonical render\n"
        codex.write_text(old_render)
        records_path = self.apply.rendered_path(self.home)
        records = json.loads(records_path.read_text())
        records["instructions"]["codex"]["file"] = self.apply.fingerprint(old_render)
        records_path.write_text(json.dumps(records))
        # cursor: a real live edit
        cursor.write_text(cursor.read_text() + "local rule\n")

        result = self.run_sync()
        self.assertEqual(codex.read_text(), rendered)
        self.assertTrue(cursor.read_text().endswith("local rule\n"))
        self.assertIn("skipped: instructions (modified in cursor): "
                      "live edited since last apply", result.stdout)


class SettingsTest(ApplyTestCase):
    def run_apply(self):
        env = dict(os.environ, HOME=str(self.home))
        return subprocess.run([
            str(REPO / "scripts" / "agents-config"), "apply", "--only", "settings",
            "--sync", "--profile", "mac-admin", "--home", str(self.home),
            "--platform", "darwin",
        ], cwd=REPO, env=env, check=True, capture_output=True, text=True)

    def test_apply_updates_both_clients_once_and_keeps_other_settings(self):
        self.write_json(".claude/settings.json", {"claudeMdExcludes": ["/other.md"]})
        self.write(".codex/config.toml",
                   'model = "m"\nproject_doc_max_bytes = 1\n\n[features]\nhooks = true\n')
        self.run_apply()
        self.assertEqual(self.apply.plan_settings(self.home), {})
        self.assertIn("in sync", self.run_apply().stdout)
        settings = json.loads((self.home / ".claude/settings.json").read_text())
        self.assertEqual(settings, {
            "claudeMdExcludes": ["/other.md", str(self.home / "AGENTS.md")],
            "cleanupPeriodDays": self.apply.CLAUDE_CLEANUP_PERIOD_DAYS,
        })
        config = tomllib.loads((self.home / ".codex/config.toml").read_text())
        self.assertEqual(config, {
            "project_doc_max_bytes": self.apply.CODEX_DOC_MAX_BYTES,
            "model": "m", "features": {"hooks": True}})

    def test_claude_cleanup_period_keeps_higher_value_and_avoids_duplicate_exclude(self):
        exclude = str(self.home / "AGENTS.md")
        self.write_json(".claude/settings.json", {
            "claudeMdExcludes": [exclude],
            "cleanupPeriodDays": 99999,
        })
        self.assertNotIn("claude-code", self.apply.plan_settings(self.home))

        for bad in (0, 30, True, "3650"):
            with self.subTest(bad=bad):
                self.write_json(".claude/settings.json", {
                    "claudeMdExcludes": [exclude],
                    "cleanupPeriodDays": bad,
                })
                self.assertIn("claude-code", self.apply.plan_settings(self.home))
                self.run_apply()
                settings = json.loads((self.home / ".claude/settings.json").read_text())
                self.assertEqual(settings, {
                    "claudeMdExcludes": [exclude],
                    "cleanupPeriodDays": self.apply.CLAUDE_CLEANUP_PERIOD_DAYS,
                })

    def test_higher_codex_limit_is_kept(self):
        self.write(".codex/config.toml", "project_doc_max_bytes = 999999\n")
        self.assertNotIn("codex", self.apply.plan_settings(self.home))


class MemoryTest(ApplyTestCase):
    def run_apply(self, *args):
        env = dict(os.environ, HOME=str(self.home))
        return subprocess.run([
            str(REPO / "scripts" / "agents-config"), *args, "--only", "memory",
            "--profile", "mac-admin", "--home", str(self.home), "--platform", "darwin",
        ], cwd=REPO, env=env, input="y\n", check=True, capture_output=True, text=True)

    def test_missing_configs_count_as_memory_on(self):
        self.assertEqual(set(self.apply.plan_memory(self.home)), {"claude-code", "codex"})

    def test_explicit_true_is_drift_and_false_is_not(self):
        self.write_json(".claude/settings.json", {"autoMemoryEnabled": True})
        self.write(".codex/config.toml", "[features]\nmemories = false\n")
        self.assertEqual(set(self.apply.plan_memory(self.home)), {"claude-code"})

    def test_codex_switch_preserves_other_tables_and_features(self):
        cases = [
            "",
            'model = "m"\n\n[mcp_servers.a]\ncommand = "a"\n',
            "[features]\nhooks = true\n\n[mcp_servers.a]\ncommand = \"a\"\n",
            "[features]\nmemories = true\nhooks = true\n",
        ]
        for before in cases:
            after = tomllib.loads(self.apply.codex_memory_off(before))
            self.assertIs(after["features"]["memories"], False, before)
            original = tomllib.loads(before)
            for key, value in original.items():
                if key != "features":
                    self.assertEqual(after[key], value, before)
            for key, value in original.get("features", {}).items():
                if key != "memories":
                    self.assertEqual(after["features"][key], value, before)

    def test_apply_turns_memory_off_and_keeps_settings(self):
        self.write_json(".claude/settings.json", {"permissions": {"allow": ["Read"]}})
        self.write(".codex/config.toml", 'model = "m"\n')
        self.run_apply("apply")
        settings = json.loads((self.home / ".claude/settings.json").read_text())
        self.assertEqual(settings, {"permissions": {"allow": ["Read"]},
                                    "autoMemoryEnabled": False})
        config = tomllib.loads((self.home / ".codex/config.toml").read_text())
        self.assertEqual(config, {"model": "m", "features": {"memories": False}})
        self.assertEqual(self.apply.plan_memory(self.home), {})

    def test_leftover_memory_files_are_reported_not_removed(self):
        self.write_json(".claude/settings.json", {"autoMemoryEnabled": False})
        self.write(".codex/config.toml", "[features]\nmemories = false\n")
        note = self.write(".claude/projects/-repo/memory/rule.md", "x\n")
        summary = self.write(".codex/memories/memory_summary.md", "y\n")
        versioned = self.write(".codex/memories_v2/memory_summary.md", "z\n")
        activity = self.write(
            ".codex/memories/extensions/skysight/resources/window.md", "w\n")
        git_obj = self.write(".codex/memories/.git/objects/00/deadbeef", "g\n")
        baseline = self.write(
            ".codex/memories/.codex-baseline/.git/codex-baseline.lock", "b\n")
        result = self.run_apply("plan")
        for ignored in (activity, git_obj, baseline):
            self.assertNotIn(str(ignored), result.stdout)
        self.assertIn("migrate-memories", result.stdout)
        for path in (note, summary, versioned):
            self.assertIn(str(path), result.stdout)
            self.assertTrue(path.exists())

    def test_claude_synced_skills_bucket_is_ignored(self):
        self.write(".claude/skills/synced/bucket/SKILL.md", "x\n")
        items, _ = self.apply.plan_skills(self.home, {}, {"name": "test"})
        self.assertNotIn("synced", items)

    def test_second_backup_in_one_run_keeps_the_original(self):
        path = self.write(".codex/config.toml", "original\n")
        self.apply.backup(path, self.home, "stamp")
        path.write_text("intermediate\n")
        self.apply.backup(path, self.home, "stamp")
        copy = self.apply.state_dir(self.home) / "backups/stamp" / str(path).lstrip("/")
        self.assertEqual(copy.read_text(), "original\n")


if __name__ == "__main__":
    unittest.main()
