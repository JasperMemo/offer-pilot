"""Exercise the dashboard through a real loopback socket, using synthetic data."""
from __future__ import annotations

import hashlib
import hmac
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch

from core import config
from dashboard.server import OfferPilotDashboardServer, create_server

JD = "岗位职责：设计示例工具并编写文档，维护演示系统。任职要求：熟悉数据建模和自动化测试。" * 3


class DashboardTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {
            config.ENV_WORKSPACE: "", config.ENV_MONITOR_ONLY: "", "DEMO_API_KEY": "",
        })
        env.start()
        self.addCleanup(env.stop)
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.workspace = self.root / "workspace"
        self.static = self.root / "static"
        self.static.mkdir()
        (self.static / "index.html").write_text(
            "<html>__BOARD_BROWSER_KEY__ __BOARD_INSTANCE__</html>", encoding="utf-8"
        )
        (self.static / "app.js").write_text("void 0;", encoding="utf-8")
        (self.static / "private.txt").write_text("hidden", encoding="utf-8")
        (self.root / "outside.js").write_text("outside", encoding="utf-8")
        self.start(self.workspace)

    def start(self, workspace, port=0):
        self.server = server = create_server(workspace, port=port, static_dir=self.static)
        self.host = f"127.0.0.1:{server.server_port}"
        thread = threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)

    def request(self, path, body=None, *, status=200, headers=None, method=None):
        method = method or ("GET" if body is None else "POST")
        outgoing = {"Host": self.host, "X-Board-Token": self.server.token}
        if method == "POST":
            outgoing.update({"Origin": "http://" + self.host, "Content-Type": "application/json"})
        outgoing.update(headers or {})
        if body is not None and not isinstance(body, bytes):
            body = json.dumps(body).encode()
        conn = HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        try:
            conn.putrequest(method, path, skip_host=True)
            if body is not None:
                outgoing.setdefault("Content-Length", str(len(body)))
            for key, value in outgoing.items():
                if value is not None:
                    for entry in value if isinstance(value, list) else [value]:
                        conn.putheader(key, entry)
            conn.endheaders(body)
            res = conn.getresponse()
            data = res.read().decode("utf-8")
            self.response_headers = res.headers
            self.assertEqual(res.status, status, data)
            for name, expected in {
                "Content-Security-Policy": "default-src 'self'; base-uri 'none'; object-src 'none'; "
                                           "frame-ancestors 'none'; form-action 'none'",
                "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY",
                "Referrer-Policy": "no-referrer", "Cross-Origin-Resource-Policy": "same-origin",
                "Cross-Origin-Opener-Policy": "same-origin", "Cache-Control": "no-store",
            }.items():
                self.assertEqual(res.headers.get_all(name), [expected], name)
            self.assertNotIn("Access-Control-Allow-Origin", res.headers)
            if res.headers.get_content_type() == "application/json" and data:
                return json.loads(data)
            return data
        finally:
            conn.close()

    def init(self, **args):
        return self.request("/api/onboarding", {"action": "init", **args})

    def command(self, op, **args):
        return self.request("/api/command", {"op": op, **args})

    def job(self):
        self.init()
        result = self.command("upsert_job", company="示例科技", title="虚拟岗位", inbound_id="IN42")
        self.assertTrue(result["created"])
        return result["job"]["id"]

    def test_binding_host_token_and_headers(self):
        self.assertEqual(self.server.server_address[0], "127.0.0.1")
        self.assertRegex(self.server.token, r"^[a-f0-9]{64}$")
        self.assertRegex(self.server.instance, r"^[a-f0-9]{32}$")
        with self.assertRaises(ValueError):
            OfferPilotDashboardServer(None, host="example.invalid", port=0)
        with OfferPilotDashboardServer(None, host="localhost", port=0) as local:
            self.assertEqual(local.server_address[0], "127.0.0.1")
            self.assertNotEqual(local.token, self.server.token)
        for host in (None, "example.invalid", "localhost:0", [self.host, self.host]):
            self.request("/health", headers={"Host": host}, status=421)
        for token in (None, "wrong", [self.server.token, self.server.token]):
            for path in ("/api/meta", "/api/unknown"):
                self.request(path, headers={"X-Board-Token": token}, status=401)
                self.assertNotIn("X-Board-Refresh", self.response_headers)
        self.request("/api/onboarding", {}, headers={"X-Board-Token": None}, status=401)
        self.request("/api/meta", method="OPTIONS", headers={"X-Board-Token": None}, status=401)
        self.request("/health", method="OPTIONS", status=501)
        self.assertFalse(self.workspace.exists())

    def test_document_injection_and_static_paths(self):
        for host in (self.host, f"localhost:{self.server.server_port}"):
            expected = hmac.new(
                self.server.token.encode(), f"browser:{self.server.instance}:{host}".encode(), "sha256"
            ).hexdigest()
            html = self.request("/", headers={"Host": host, "Sec-Fetch-Dest": "document"})
            self.assertIn(expected, html)
            self.assertIn(self.server.instance, html)
            self.assertNotIn(self.server.token, html)
            self.request("/api/meta", headers={"Host": host, "X-Board-Token": expected})
        self.request("/api/meta", headers={"X-Board-Token": expected}, status=401)
        for path in ("/", "/index.html", "/index.html?test"):
            self.request(path, headers={"Sec-Fetch-Dest": "script"}, status=403)
        self.assertEqual(self.request("/app.js?v=1"), "void 0;")
        self.assertEqual(self.request("/app.js", method="HEAD"), "")
        for path in ("/private.txt", "/absent.js"):
            self.request(path, status=404)
        for path in ("/../outside.js", "/%2e%2e%2foutside.js", "/..%5coutside.js", "/x:y.js"):
            self.request(path, status=403)
        self.init()
        for ident in ("..", "%2e%2e", "..%2fother", "invalid%5cjob", "foo/bar"):
            self.request("/api/board/" + ident, status=400)

    def test_same_origin_refresh_requires_previous_key(self):
        prior = self.server
        old_key = prior.browser_key(self.host)
        prior.shutdown()
        prior.server_close()
        self.start(self.workspace, prior.server_port)
        headers = {
            "X-Board-Instance": prior.instance, "X-Board-Token": old_key,
            "Sec-Fetch-Site": "same-origin",
        }
        for change in ({"Sec-Fetch-Site": "cross-site"}, {"X-Board-Token": "wrong"},
                       {"X-Board-Instance": "other"}, {"Origin": "null"}):
            self.request("/api/meta", headers={**headers, **change}, status=401)
            self.assertNotIn("X-Board-Refresh", self.response_headers)
        self.request("/api/meta", headers=headers, status=401)
        self.assertEqual(self.response_headers["X-Board-Refresh"], "reload")
        self.assertEqual(self.response_headers["X-Board-Instance"], self.server.instance)

    def test_post_guards(self):
        for origin in (None, "null", "http://localhost:0", ["http://" + self.host] * 2):
            self.request("/api/onboarding", {}, headers={"Origin": origin}, status=403)
        for content_type in ("text/plain", None, "application/jsonp"):
            self.request("/api/onboarding", {}, headers={"Content-Type": content_type}, status=415)
        for length in (None, "-1", "0", "1048577", "abc", ["2", "2"]):
            self.request("/api/onboarding", b"", headers={"Content-Length": length}, status=413)
        self.request("/api/onboarding", {}, headers={"Transfer-Encoding": "chunked"}, status=413)
        for body in (b"invalid", b"[]", b"\xff"):
            self.request("/api/onboarding", body, status=400)
        self.assertFalse(self.workspace.exists())
        self.request("/api/onboarding", b"{}" + b" " * (1024 * 1024 - 2),
                     headers={"Content-Type": "application/json; charset=utf-8"})

    def test_cold_start_and_settings(self):
        self.start(None)
        health = self.request("/health", headers={"X-Board-Token": None})
        self.assertFalse(health["initialized"])
        self.assertFalse(health["workspace_configured"])
        self.assertNotIn(str(self.root), str(health))
        defaults = self.request("/api/meta")
        self.assertIn("product_ops", defaults["presets"])
        provider_name = next(row["name"] for row in defaults["providers"] if row["api_key_env"])
        self.request("/api/board", status=409)
        self.request("/api/onboarding", {"action": "init"}, status=400)
        key = secrets.token_hex(20)
        meta = self.init(
            workspace=str(self.workspace), preset="product_ops", city_groups={"示例市": ["示例区"]},
            provider_mode="api", provider=provider_name, api_key_env="DEMO_API_KEY", api_key=key,
        )
        self.assertTrue(meta["initialized"])
        self.assertEqual(meta, self.request("/api/meta"))
        self.assertTrue(self.request("/health")["workspace_configured"])
        self.assertEqual(meta["profile_preset"], "product_ops")
        self.assertEqual(meta["city_groups"]["示例市"], ["示例区"])
        self.assertEqual(meta["provider_mode"], "api")
        provider = next(row for row in meta["providers"] if row["name"] == provider_name)
        self.assertTrue(provider["ready"])
        self.assertEqual(provider["api_key_masked"], config.mask_secret(key))
        self.assertNotIn(key, str(meta))
        self.assertEqual(config.load_dotenv(self.workspace / ".env")["DEMO_API_KEY"], key)
        config_file = self.workspace / "config.json"
        original = config_file.read_text(encoding="utf-8")
        self.assertNotIn(key, original)
        for invalid in ({"api_key": key}, {"ai_providers": {"demo": {"api_key": key}}}):
            error = self.request("/api/settings", {"config": invalid}, status=400)
            self.assertNotIn(key, str(error))
        self.request("/api/settings", {"config": {"profile_preset": "unknown"}}, status=400)
        self.request("/api/settings", {"secrets": {"DEMO_API_KEY": "bad\nvalue"}}, status=400)
        self.assertEqual(config_file.read_text(encoding="utf-8"), original)
        replacement = secrets.token_hex(16)
        meta = self.request("/api/settings", {
            "config": {"custom_role_tracks": ["虚拟方向"]}, "secrets": {"DEMO_API_KEY": replacement},
        })
        self.assertIn("虚拟方向", meta["role_tracks"])
        self.assertNotIn(replacement, str(meta) + config_file.read_text(encoding="utf-8"))
        self.assertEqual(config.load_dotenv(self.workspace / ".env")["DEMO_API_KEY"], replacement)

    def test_switch_and_monitor_only(self):
        uid = self.job()
        other = self.root / "second"
        self.request("/api/onboarding", {"action": "switch", "workspace": str(other)}, status=400)
        self.assertFalse(other.exists())
        self.assertEqual(self.init(workspace=str(other), provider_mode="mcp")["provider_mode"], "mcp")
        self.assertEqual(self.request("/api/board")["jobs"], [])
        self.request("/api/onboarding", {"action": "switch", "workspace": str(self.workspace)})
        self.assertEqual(self.request("/api/board")["jobs"][0]["id"], uid)
        with patch.dict(os.environ, {config.ENV_MONITOR_ONLY: "1"}):
            self.request("/api/settings", {"secrets": {"DEMO_API_KEY": "x"}}, status=403)
            self.request("/api/onboarding", {}, status=403)
            self.request("/api/command", {"op": "progress", "job_id": uid, "action": "focus",
                                          "version": 1}, status=403)
        self.assertFalse((self.workspace / ".env").exists())

    def test_job_commands_and_sync(self):
        uid = self.job()
        jd = self.command("save_jd", job_id=uid, body=JD, revision=0, source="user")
        self.assertEqual((jd["status"], jd["revision"]), ("ready", 1))
        detail = self.request("/api/board/IN42")
        self.assertEqual(detail["jd"]["body"], JD)
        args = dict(job_id=uid, action="focus", version=detail["job"]["version"], request_id="focus-1")
        progress = self.command("progress", **args)
        self.assertTrue(progress["job"]["focused"])
        self.assertEqual(self.command("progress", **args), progress)
        self.request("/api/command", {"op": "progress", **args, "request_id": "stale"}, status=409)
        added = self.command("add_todo", job_id=uid, kind="follow_up", version=progress["version"])
        board = self.request("/api/board")
        self.assertEqual(board["summary"], {"active": 1, "focused": 1, "interviews": 0, "todos": 1})
        self.assertEqual(board["sync_pending_count"], 1)
        result = self.command("resolve", job_id=uid, todo_id=added["todos"][0]["todo_id"],
                              decision="complete", version=added["version"])
        self.assertEqual(result["todos"], [])
        batch = self.request("/api/sync/pull?limit=1")
        self.assertEqual(batch["events"][0]["job_id"], uid)
        cursor = {"cursor": batch["next_cursor"]}
        self.assertEqual(self.request("/api/sync/ack", cursor)["newly_acked"], 1)
        self.assertTrue(self.request("/api/sync/ack", cursor)["idempotent"])
        self.assertEqual(self.request("/api/sync/pull")["count"], 0)

    def test_proposal_confirmation(self):
        uid = self.job()
        proposal = self.command("propose_change", job_id=uid, kind="close_job", event_key="demo",
                                title="确认归档", before_text="活跃", proposed_text="结束")
        pid = proposal["proposal_id"]
        result = self.command("resolve", job_id=uid, todo_id=pid, decision="accept", version=1)
        pending = result["todos"][0]
        self.assertEqual(pending["apply_state"], "pending_apply")
        args = {"proposal_id": pid, "operation_id": pending["operation_id"]}
        self.request("/api/command", {"op": "finalize_proposal", **args, "ok": "false"}, status=400)
        self.command("finalize_proposal", **args, ok=True)
        self.assertEqual(self.request("/api/board/" + uid)["job"]["state"], "已结束")

    def test_clipboard_confirmation(self):
        uid = self.job()
        self.request("/api/clipboard/export", {"job_id": uid}, status=409)
        self.command("save_jd", job_id=uid, body=JD, revision=0)
        detail = self.request("/api/board/" + uid)
        packet = self.request("/api/clipboard/export", {
            "job_id": uid, "schema": "job_match_v1", "profile_summary": "虚构信息 demo@example.invalid",
        })
        self.assertIn("OFFER_PILOT_RESULT", packet["prompt"])
        self.assertIn(JD, packet["prompt"])
        self.assertNotIn("demo@example.invalid", packet["prompt"])
        raw = ('以下是分析结果\n```json\n{“job_id”:“' + uid + '”,“schema”:“job_match_v1”,'
               '“match”:“经验匹配”,“risk”:“待核实出差频率”,}\n```\n供参考')
        self.request("/api/clipboard/parse", {"raw_text": raw, "expected_job_id": "other"}, status=409)
        preview = self.request("/api/clipboard/parse", {"raw_text": raw, "expected_job_id": uid})
        self.assertTrue(preview["requires_confirmation"])
        self.assertTrue(preview["warnings"])
        apply = {"data": preview["data"], "confirmed": True, "version": detail["job"]["version"],
                 "request_id": "apply-1"}
        for invalid in ({"confirmed": False}, {"confirmed": 1}, {"version": None}, {"request_id": ""}):
            self.request("/api/clipboard/apply", {**apply, **invalid}, status=400)
        self.assertEqual(self.request("/api/board/" + uid), detail)
        updated = self.request("/api/clipboard/apply", apply)
        self.assertEqual(self.request("/api/clipboard/apply", apply), updated)
        job = self.request("/api/board/" + uid)["job"]
        self.assertEqual((job["match"], job["risk"]), ("经验匹配", "待核实出差频率"))

    def test_resumes_only_visible_files(self):
        self.init()
        root = self.workspace / "resumes"
        for rel in ("cover.md", "drafts/a.md", ".env", ".hidden/b.md", "drafts/.internal"):
            file = root / rel
            file.parent.mkdir(exist_ok=True)
            file.write_bytes(b"demo")
        files = self.request("/api/resumes")["files"]
        self.assertEqual(files, [{"path": "cover.md", "size": 4}, {"path": "drafts/a.md", "size": 4}])
        self.request("/api/resumes/../config.json", status=404)
        self.assertEqual(self.request("/api/resumes?path=../")["files"], files)

    def test_linked_directories_stay_outside_dashboard(self):
        self.init()
        outside = self.root / "other"
        outside.mkdir()
        (outside / "other.js").write_bytes(b"demo")
        for base in (self.workspace / "resumes", self.static):
            link = base / "external"
            if os.name == "nt":
                # Directory junctions work without the Windows symlink privilege.
                import _winapi
                _winapi.CreateJunction(str(outside), str(link))
            else:
                link.symlink_to(outside, target_is_directory=True)
        self.request("/external/other.js", status=403)
        self.assertEqual(self.request("/api/resumes")["files"], [])


if __name__ == "__main__":
    unittest.main()
