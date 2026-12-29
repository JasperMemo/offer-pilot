"""Unit tests for clipboard protocol, AI provider guardrails, stdlib MCP server, and CLI."""
from __future__ import annotations

import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from core.cli import main as cli_main
from core.clipboard_protocol import build_task_packet, parse_result_packet
from core.config import ENV_MONITOR_ONLY, init_workspace, load_config, save_config
from core.engine import OfferPilotEngine
from core.mcp_server import OfferPilotMCPServer
from core.models import CoreError
from core.providers import ProviderRouter


class ClipboardProvidersMcpCliTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.ws = Path(self._tmp.name) / "ws"
        init_workspace(self.ws)
        self.engine = OfferPilotEngine(self.ws)
        self.job = self.engine.upsert_job(
            company="示例未来",
            title="AI 交付工程师",
            location="杭州·余杭",
            salary_text="25K-35K",
        )["job"]

    def tearDown(self) -> None:
        os.environ.pop(ENV_MONITOR_ONLY, None)
        self._tmp.cleanup()

    def test_clipboard_export_and_fault_tolerant_parse(self) -> None:
        packet = build_task_packet(
            schema="job_match_v1",
            job=self.job,
            jd_body="岗位职责：负责 AI 工作流落地。\n任职要求：熟悉 Python 与状态机。",
            profile_summary="3 年 B 端系统经验（E2 可追溯）",
        )
        self.assertIn("OFFER_PILOT_RESULT", packet["prompt"])
        self.assertIn(self.job["id"], packet["prompt"])

        # Messy Doubao/Kimi web reply: leading prose + smart quotes + trailing comma + trailing prose
        messy_reply = (
            "好的，以下是我为您整理的客观评估结果：\n\n"
            "```OFFER_PILOT_RESULT\n"
            "{\n"
            "  “schema”: “job_match_v1”,\n"
            f"  “job_id”: “{self.job['id']}”,\n"
            "  “score”: 86,\n"
            "  “tier”: “A”,\n"
            "  “match”: “核心 B 端与 AI 工作流高度贴合”,\n"
            "  “risk”: “需核实出差频次”,\n"
            "}\n"
            "```\n"
            "希望对您有帮助！"
        )
        parsed = parse_result_packet(messy_reply, expected_job_id=self.job["id"])
        self.assertTrue(parsed["ok"])
        self.assertTrue(parsed["requires_confirmation"])
        self.assertEqual(parsed["data"]["score"], 86)
        self.assertEqual(parsed["data"]["tier"], "A")
        self.assertGreaterEqual(len(parsed["warnings"]), 1)

        # Fallback to plain ```json``` block
        fallback_reply = (
            "分析完成：\n```json\n"
            + json.dumps({
                "schema": "greeting_draft_v1",
                "job_id": self.job["id"],
                "draft": "您好，看到贵司 AI 交付岗位，结合我 3 年相关落地经验，期待进一步沟通。",
            }, ensure_ascii=False)
            + "\n```"
        )
        parsed2 = parse_result_packet(fallback_reply, expected_job_id=self.job["id"])
        self.assertEqual(parsed2["source"], "json_fence")
        self.assertEqual(parsed2["schema"], "greeting_draft_v1")

        # Job ID mismatch is strictly blocked
        with self.assertRaises(CoreError) as ctx:
            parse_result_packet(messy_reply, expected_job_id="0000000000")
        self.assertEqual(ctx.exception.code, "job_id_mismatch")

    def test_provider_router_guardrails(self) -> None:
        router = ProviderRouter(self.ws)
        statuses = {s["name"]: s for s in router.list_provider_status()}
        self.assertTrue(statuses["clipboard_manual"]["ready"])
        self.assertFalse(statuses["local_codex_cli"]["ready"])

        # Default clipboard handoff works with zero API keys
        res = router.invoke(prompt="评估一下这个岗位")
        self.assertEqual(res["mode"], "clipboard_handoff")
        self.assertTrue(res["requires_manual_paste"])

        # local_cli rejects disabled provider, forbidden flags, and allow_network_write=True
        with self.assertRaises(CoreError) as ctx_dis:
            router.invoke(prompt="hi", provider_name="local_codex_cli")
        self.assertEqual(ctx_dis.exception.code, "provider_disabled")

        cfg = load_config(self.ws)
        cfg["ai_providers"]["unsafe_cli"] = {
            "type": "local_cli",
            "enabled": True,
            "command": ["codex", "exec", "--yolo", "-"],
        }
        cfg["ai_providers"]["net_write_cli"] = {
            "type": "local_cli",
            "enabled": True,
            "preset": "codex_cli",
            "allow_network_write": True,
        }
        save_config(self.ws, cfg)
        router2 = ProviderRouter(self.ws)

        with self.assertRaises(CoreError) as ctx_flag:
            router2.invoke(prompt="hi", provider_name="unsafe_cli")
        self.assertEqual(ctx_flag.exception.code, "unsafe_cli_flag")

        with self.assertRaises(CoreError) as ctx_net:
            router2.invoke(prompt="hi", provider_name="net_write_cli")
        self.assertEqual(ctx_net.exception.code, "unsafe_cli_policy")

    def test_stdlib_mcp_server_lazy_loading_and_monitor_only(self) -> None:
        server = OfferPilotMCPServer(self.ws, lazy=True)

        init_resp = server.handle_message({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        self.assertEqual(init_resp["result"]["serverInfo"]["name"], "offer-pilot")

        # Lazy mode starts with only 3 core tools
        list_lazy = server.handle_message({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        lazy_names = [t["name"] for t in list_lazy["result"]["tools"]]
        self.assertEqual(lazy_names, ["offer_pilot_load", "board_summary", "sync_pull"])

        # Load full tools dynamically
        load_resp = server.handle_message({
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "offer_pilot_load", "arguments": {"scope": "full"}},
        })
        self.assertFalse(load_resp["result"]["isError"])
        list_full = server.handle_message({"jsonrpc": "2.0", "id": 4, "method": "tools/list"})
        full_names = [t["name"] for t in list_full["result"]["tools"]]
        self.assertIn("jd_put", full_names)
        self.assertIn("clipboard_export", full_names)

        # Call jd_get via MCP
        jd_resp = server.handle_message({
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {"name": "jd_get", "arguments": {"job_id": self.job["id"]}},
        })
        jd_payload = json.loads(jd_resp["result"]["content"][0]["text"])
        self.assertEqual(jd_payload["status"], "missing")

        # Monitor-only mode hides write tools & blocks write calls
        os.environ[ENV_MONITOR_ONLY] = "1"
        list_ro = server.handle_message({"jsonrpc": "2.0", "id": 6, "method": "tools/list"})
        ro_names = [t["name"] for t in list_ro["result"]["tools"]]
        self.assertNotIn("jd_put", ro_names)
        self.assertNotIn("sync_ack", ro_names)
        write_attempt = server.handle_message({
            "jsonrpc": "2.0",
            "id": 7,
            "method": "tools/call",
            "params": {
                "name": "jd_put",
                "arguments": {"job_id": self.job["id"], "body": "test", "revision": 0, "source": "feed"},
            },
        })
        self.assertTrue(write_attempt["result"]["isError"])

    def test_cli_end_to_end_commands(self) -> None:
        ws2 = Path(self._tmp.name) / "cli-ws"
        out = io.StringIO()
        with patch("sys.stdout", out):
            rc = cli_main(["init", "--workspace", str(ws2), "--preset", "general_tech"])
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(out.getvalue())["preset"], "general_tech")

        # Status on initialized workspace
        out2 = io.StringIO()
        with patch("sys.stdout", out2):
            rc2 = cli_main(["status", "--workspace", str(self.ws)])
        self.assertEqual(rc2, 0)
        status_obj = json.loads(out2.getvalue())
        self.assertEqual(status_obj["job_count"], 1)

        # jd put via stdin -> jd get
        jd_in = io.StringIO(json.dumps({
            "body": "岗位职责：负责核心系统设计与代码评审，推动团队工程质量持续提升。\n任职要求：3年以上 Python 或后端开发经验，熟悉数据库事务与并发控制。",
            "revision": 0,
            "source": "user",
        }, ensure_ascii=False))
        out3 = io.StringIO()
        with patch("sys.stdin", jd_in), patch("sys.stdout", out3):
            rc3 = cli_main(["jd", "--workspace", str(self.ws), "put", self.job["id"]])
        self.assertEqual(rc3, 0)
        self.assertEqual(json.loads(out3.getvalue())["status"], "ready")


if __name__ == "__main__":
    unittest.main()
