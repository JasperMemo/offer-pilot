"""Static security guards for dashboard/static/*, favicon 204, and CLI import/serve wiring."""
from __future__ import annotations

import http.client
import io
import json
from pathlib import Path
import re
import tempfile
import threading
import unittest
from unittest.mock import patch

from core.cli import main as cli_main
from core.config import init_workspace
from dashboard.server import create_server

ROOT = Path(__file__).resolve().parents[1]
STATIC_DIR = ROOT / "dashboard" / "static"


class FrontendGuardAndCliWiringTests(unittest.TestCase):
    def test_static_assets_csp_and_security_guards(self) -> None:
        required_files = ("index.html", "app.css", "app.js")
        for name in required_files:
            self.assertTrue((STATIC_DIR / name).is_file(), f"Missing static file: {name}")

        html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
        self.assertIn('name="board-key"', html)
        self.assertIn("__BOARD_BROWSER_KEY__", html)
        self.assertIn('name="board-instance"', html)
        self.assertIn("__BOARD_INSTANCE__", html)
        self.assertNotRegex(html, r"(?i)<script(?![^>]*\bsrc=)[^>]*>")
        self.assertNotRegex(html, r"(?i)<style\b")
        self.assertNotRegex(html, r"(?i)\son[a-z]+\s*=")

        allowed_text = {".html", ".css", ".js", ".svg"}
        allowed_binary = {".png", ".ico"}
        for path in sorted(STATIC_DIR.iterdir()):
            if not path.is_file():
                continue
            suffix = path.suffix.lower()
            self.assertIn(
                suffix,
                allowed_text | allowed_binary,
                f"Unexpected static asset type: {path.name}",
            )
            if suffix in allowed_binary:
                raw = path.read_bytes()
                self.assertGreater(len(raw), 0, f"Empty binary static asset: {path.name}")
                if suffix == ".png":
                    self.assertTrue(
                        raw.startswith(b"\x89PNG\r\n\x1a\n"),
                        f"Invalid PNG header in {path.name}",
                    )
                continue
            src = path.read_text(encoding="utf-8")
            # Zero external URLs except SVG XML namespace
            self.assertNotRegex(
                src,
                r"(?i)https?://(?!www\.w3\.org/2000/svg)",
                f"Forbidden external URL in {path.name}",
            )
            self.assertNotRegex(
                src,
                r"\b(?:XMLHttpRequest|WebSocket|sendBeacon|eval)\b|window\.open\s*\(",
                f"Forbidden browser primitive in {path.name}",
            )
            self.assertNotIn("innerHTML", src, f"Unsafe innerHTML usage in {path.name}")
            self.assertNotRegex(src, r"自动投递|自动发消息", f"Forbidden auto-action copy in {path.name}")

        app_js = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
        self.assertIn("noopener noreferrer", app_js)
        self.assertIn("_blank", app_js)
        self.assertIn("X-Board-Token", app_js)

    def test_live_server_serves_real_static_and_favicon_204(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp) / "ws"
            init_workspace(ws)
            server = create_server(ws, port=0)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                host = f"127.0.0.1:{server.server_port}"
                conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
                try:
                    # 1. / returns index.html with injected HMAC browser key and CSP header
                    conn.request("GET", "/", headers={"Host": host, "Sec-Fetch-Dest": "document"})
                    resp = conn.getresponse()
                    body = resp.read().decode("utf-8")
                    self.assertEqual(resp.status, 200)
                    self.assertIn("default-src 'self'", resp.getheader("Content-Security-Policy", ""))
                    self.assertNotIn("__BOARD_BROWSER_KEY__", body)
                    self.assertNotIn("__BOARD_INSTANCE__", body)

                    # 2. /favicon.ico returns 204 cleanly (zero browser console 404)
                    conn.request("GET", "/favicon.ico", headers={"Host": host})
                    fav = conn.getresponse()
                    fav.read()
                    self.assertEqual(fav.status, 204)
                    self.assertIn("default-src 'self'", fav.getheader("Content-Security-Policy", ""))

                    # 3. /app.css & /app.js served with correct MIME types
                    conn.request("GET", "/app.css", headers={"Host": host})
                    css_resp = conn.getresponse()
                    css_resp.read()
                    self.assertEqual(css_resp.status, 200)
                    self.assertIn("text/css", css_resp.getheader("Content-Type", ""))

                    conn.request("GET", "/app.js", headers={"Host": host})
                    js_resp = conn.getresponse()
                    js_resp.read()
                    self.assertEqual(js_resp.status, 200)
                    self.assertIn("text/javascript", js_resp.getheader("Content-Type", ""))

                    if (STATIC_DIR / "favicon.png").is_file():
                        conn.request("GET", "/favicon.png", headers={"Host": host})
                        png_resp = conn.getresponse()
                        png_bytes = png_resp.read()
                        self.assertEqual(png_resp.status, 200)
                        self.assertIn("image/png", png_resp.getheader("Content-Type", ""))
                        self.assertTrue(png_bytes.startswith(b"\x89PNG\r\n\x1a\n"))
                finally:
                    conn.close()
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=3)

    def test_cli_import_command_dry_run_and_apply(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp) / "ws"
            init_workspace(ws)
            csv_file = Path(tmp) / "sample.csv"
            csv_file.write_text(
                "公司,岗位,地点,薪资,链接\n"
                "示例科技,后端研发工程师,北京·海淀,25K-35K,https://jobs.example.test/p/301\n",
                encoding="utf-8",
            )

            out_dry = io.StringIO()
            with patch("sys.stdout", out_dry):
                rc1 = cli_main(["import", str(csv_file), "--workspace", str(ws), "--dry-run"])
            self.assertEqual(rc1, 0)
            dry_obj = json.loads(out_dry.getvalue())
            self.assertTrue(dry_obj["dry_run"])
            self.assertEqual(dry_obj["created"], 0)
            self.assertEqual(dry_obj["deduped"], 1)

            out_real = io.StringIO()
            with patch("sys.stdout", out_real):
                rc2 = cli_main(["import", str(csv_file), "--workspace", str(ws)])
            self.assertEqual(rc2, 0)
            real_obj = json.loads(out_real.getvalue())
            self.assertEqual(real_obj["created"], 1)
            self.assertTrue((ws / "jobs" / "shortlist.md").is_file())


if __name__ == "__main__":
    unittest.main()
