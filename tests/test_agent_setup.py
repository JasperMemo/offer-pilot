"""Workflow, screenshot and local MCP setup tests with isolated client files."""
from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import tomllib
import unittest
from unittest.mock import patch

from core.agent_setup import SUPPORTED_TARGETS, render_agent_bundle, setup_agent_config
from core.cli import main as cli_main
from core.clipboard_protocol import FENCE_TAG, build_screenshot_prompt, parse_result_packet
from core.config import init_workspace, load_config, resolve_enabled_modules, save_config
from core.models import CoreError


class AgentSetupTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.ws = self.root / "示例 工作区"
        self.repo = self.root / "示例 仓库"
        self.enterContext(patch.object(Path, "home", return_value=self.root / "home"))

    def test_workflow_tiers_and_overrides(self) -> None:
        defaults = {
            "evidence_ledger": True, "resume_tailoring": True, "knowledge_distill": False,
            "multi_agent_skills": True, "interview_review": True,
        }
        self.assertEqual(resolve_enabled_modules({}), defaults)
        self.assertEqual(init_workspace(self.ws)["workflow_tier"], "standard")
        for tier, expected in (
            ("standard", defaults),
            ("lite", {key: key == "interview_review" for key in defaults}),
            ("pro", dict.fromkeys(defaults, True)),
        ):
            with self.subTest(tier=tier):
                init_workspace(self.ws, tier=tier, force_config=True)
                cfg = load_config(self.ws)
                self.assertEqual(cfg["workflow_tier"], tier)
                self.assertEqual(cfg["enabled_modules"], {})
                self.assertEqual(resolve_enabled_modules(cfg), expected)
                cfg["enabled_modules"] = {"knowledge_distill": True, "interview_review": False}
                save_config(self.ws, cfg)
                init_workspace(self.ws)
                self.assertEqual(resolve_enabled_modules(load_config(self.ws)), expected | cfg["enabled_modules"])
                self.assertEqual(resolve_enabled_modules({"workflow_tier": tier}), expected)
        with self.assertRaises(CoreError):
            init_workspace(self.root / "invalid", tier="other")
        self.assertFalse((self.root / "invalid").exists())

    def test_screenshot_transcription(self) -> None:
        packet = build_screenshot_prompt(source_hint="示例渠道", extra_note="保留段落")
        self.assertEqual(packet["schema"], "job_import_v1")
        self.assertEqual(packet["fence_tag"], FENCE_TAG)
        fence = "```"
        for text in ("示例渠道", "保留段落", "留空", "严禁编造", fence + FENCE_TAG, '"jd_body"'):
            self.assertIn(text, packet["prompt"])
        jd = "示例岗位职责。负责“示例”组件，校验 ,} 模式。" + "岗位说明。" * 700
        raw = (
            f"以下为转录结果\n{fence}{FENCE_TAG}\n"
            '{“schema”:“job_import_v1”,“company”:“示例科技”,“title”:“虚拟岗位”,'
            f'“jd_body”:“{jd}”,}}\n{fence}\n请确认。'
        )
        parsed = parse_result_packet(raw)
        self.assertTrue(parsed["requires_confirmation"])
        self.assertTrue(parsed["warnings"])
        self.assertNotIn("job_id", parsed["data"])
        self.assertEqual(parsed["data"]["jd_body"], jd)
        self.assertEqual(len(parse_result_packet(raw.replace(jd, jd * 6))["data"]["jd_body"]), 20000)
        with self.assertRaises(CoreError):
            parse_result_packet(raw.replace("示例科技", ""))
        with self.assertRaises(CoreError):
            parse_result_packet('{"schema":"job_match_v1","match":"示例","risk":"待核实"}')
        with self.assertRaises(CoreError) as caught:
            parse_result_packet(raw, expected_job_id="012345abcd")
        self.assertEqual(caught.exception.code, "job_id_mismatch")

    def test_bundle_paths_and_boundaries(self) -> None:
        bundle = render_agent_bundle(self.ws, repo_root=self.repo)
        prompt = bundle["steward_install_prompt"]
        for value in (str(self.ws), str(self.repo), "pilot-steward", "job-*", "MEMORY.md"):
            self.assertIn(value, prompt)
        stdio = json.loads(bundle["mcp_json_snippet"])["mcpServers"]["offer-pilot"]
        self.assertIn(str(self.ws), stdio["args"])
        self.assertEqual(stdio["env"]["PYTHONPATH"], str(self.repo))
        opencode = json.loads(bundle["opencode_snippet"])["mcp"]["offer-pilot"]
        self.assertEqual(opencode["command"], [stdio["command"], *stdio["args"]])
        self.assertEqual(opencode["environment"], stdio["env"])
        codex = tomllib.loads(bundle["codex_toml_snippet"])["mcp_servers"]["offer-pilot"]
        self.assertIn(str(self.ws), codex["args"])
        self.assertEqual(codex["cwd"], str(self.repo))
        for target in SUPPORTED_TARGETS:
            command = bundle["cli_commands"][target]
            self.assertIn(f"offer-pilot setup-agent --target {target}", command)
            self.assertIn(str(self.ws), command)
            self.assertTrue(command.endswith("--apply"))
        boundaries = bundle["compliance_boundaries"]
        self.assertTrue(boundaries["green"])
        for term in ("政府官网", "登录墙", "自动投递"):
            self.assertIn(term, "".join(boundaries["red"]))
        self.assertFalse(list(self.root.iterdir()))

    def test_mcp_launch_from_external_directory(self) -> None:
        bundle = render_agent_bundle(self.ws)
        server = json.loads(bundle["mcp_json_snippet"])["mcpServers"]["offer-pilot"]
        proc = subprocess.run(
            [server["command"], *server["args"]], cwd=self.root, env={**os.environ, **server["env"]},
            input='{"jsonrpc":"2.0","id":1,"method":"ping"}\n', capture_output=True,
            encoding="utf-8", timeout=15, check=True,
        )
        self.assertEqual(json.loads(proc.stdout), {"jsonrpc": "2.0", "id": 1, "result": {}})
        self.assertTrue((self.ws / "config.json").is_file())

    def test_setup_dry_run_and_new_files(self) -> None:
        for target in SUPPORTED_TARGETS:
            with self.subTest(target=target):
                result = setup_agent_config(target, self.ws)
                self.assertFalse(result["applied"])
                self.assertIsNone(result["backup_path"])
                self.assertIn("offer-pilot", result["preview"])
                self.assertTrue(Path(result["config_path"]).is_relative_to(self.root))
        self.assertFalse(list(self.root.iterdir()))
        for target in SUPPORTED_TARGETS:
            result = setup_agent_config(target, self.ws, apply=True)
            self.assertTrue(result["applied"])
            self.assertIsNone(result["backup_path"])
            self.assertTrue(Path(result["config_path"]).is_file())

    def _apply_twice(self, target: str, path: Path, original: bytes) -> str:
        path.write_bytes(original)
        preview = setup_agent_config(target, self.ws, config_path=path)
        self.assertNotIn("unrelated", preview["preview"])
        self.assertEqual(path.read_bytes(), original)
        self.assertFalse(list(path.parent.glob(path.name + "*.bak")))
        first = setup_agent_config(target, self.ws, config_path=path, apply=True)
        self.assertTrue(first["applied"])
        self.assertEqual(first["preview"], preview["preview"])
        backup = Path(first["backup_path"])
        self.assertRegex(backup.name, r"\d{8}T\d+Z\..*\.bak$")
        self.assertEqual(backup.read_bytes(), original)
        updated = path.read_bytes()
        second = setup_agent_config(target, self.ws, config_path=path, apply=True)
        self.assertEqual(path.read_bytes(), updated)
        self.assertNotEqual(second["backup_path"], first["backup_path"])
        self.assertEqual(Path(second["backup_path"]).read_bytes(), updated)
        self.assertEqual(backup.read_bytes(), original)
        return updated.decode("utf-8")

    def test_json_preserves_other_servers(self) -> None:
        for target in ("claude", "cursor", "opencode"):
            with self.subTest(target=target):
                key = "mcp" if target == "opencode" else "mcpServers"
                other = {"command": "unrelated"}
                original = {key: {"unrelated": other, "offer-pilot": {}}, "custom": [False, "示例"]}
                content = self._apply_twice(
                    target, self.root / f"{target}.json", json.dumps(original).encode("utf-8"),
                )
                merged = json.loads(content)
                self.assertEqual(merged[key]["unrelated"], other)
                self.assertEqual(merged["custom"], original["custom"])
                self.assertIn("command", merged[key]["offer-pilot"])

    def test_codex_preserves_tables_and_custom_settings(self) -> None:
        before = '# unrelated\n[mcp_servers.other]\ncommand = "unrelated"\n'
        after = '\n# another table\n[features]\nexample = true\n'
        original = before + '[mcp_servers.offer-pilot]\ncommand = "old"\nargs = [\n "old",\n]\nenabled = false\n' + after
        content = self._apply_twice("codex", self.root / "config.toml", original.encode())
        self.assertTrue(content.startswith(before))
        self.assertTrue(content.endswith(after))
        self.assertEqual(content.count('[mcp_servers."offer-pilot"]'), 1)
        server = tomllib.loads(content)["mcp_servers"]["offer-pilot"]
        self.assertIn(str(self.ws), server["args"])
        self.assertFalse(server["enabled"])

    def test_reject_invalid_configs_without_overwriting(self) -> None:
        for target, name, invalid in (
            ("codex", "bad.toml", b"[invalid"),
            ("claude", "bad.json", b'{"mcpServers": []}'),
            ("cursor", "duplicate.json", b'{"a":1,"a":2}'),
            ("opencode", "bad.txt", b"{}"),
        ):
            with self.subTest(target=target):
                path = self.root / name
                path.write_bytes(invalid)
                with self.assertRaises(CoreError):
                    setup_agent_config(target, self.ws, config_path=path, apply=True)
                self.assertEqual(path.read_bytes(), invalid)
        self.assertFalse(list(self.root.glob("*.bak")))

    def test_failed_replace_preserves_original_and_backup(self) -> None:
        path = self.root / "client.json"
        path.write_bytes(b"{}")
        with patch.object(Path, "replace", side_effect=PermissionError), self.assertRaises(CoreError):
            setup_agent_config("cursor", self.ws, config_path=path, apply=True)
        self.assertEqual(path.read_bytes(), b"{}")
        backup, = self.root.glob("*.bak")
        self.assertEqual(backup.read_bytes(), b"{}")
        self.assertEqual(set(self.root.iterdir()), {path, backup})

    def test_cli_setup_and_init(self) -> None:
        path = self.root / "client.json"
        args = ["setup-agent", "--workspace", str(self.ws), "--target", "cursor", "--config-path", str(path)]
        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(cli_main(args), 0)
        self.assertFalse(json.loads(output.getvalue())["applied"])
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            cli_main([*args, "--app"])
        self.assertFalse(path.exists())
        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(cli_main([*args, "--apply"]), 0)
        self.assertTrue(json.loads(output.getvalue())["applied"])
        self.assertIn("offer-pilot", json.loads(path.read_text(encoding="utf-8"))["mcpServers"])
        with redirect_stdout(io.StringIO()):
            self.assertEqual(cli_main(["init", "--workspace", str(self.ws), "--tier", "lite"]), 0)
        self.assertEqual(load_config(self.ws)["workflow_tier"], "lite")
