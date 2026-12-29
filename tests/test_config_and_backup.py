"""Unit tests for workspace config, presets, .env isolation, WAL DB, and backup."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest

from core.config import (
    active_role_tracks,
    classify_city,
    init_workspace,
    load_config,
    mask_secret,
    resolve_secret,
    save_config,
    set_secret,
)
from core.db import backup_workspace
from core.engine import OfferPilotEngine
from core.mask import canonicalize_url, clean_text, sanitize_url
from core.models import CoreError


class ConfigAndBackupTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.ws = Path(self._tmp.name) / "demo-ws"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_init_workspace_presets_and_city_classification(self) -> None:
        info = init_workspace(self.ws, preset="product_ops")
        self.assertEqual(info["preset"], "product_ops")
        self.assertEqual(info["database"]["journal_mode"], "wal")
        self.assertEqual(info["database"]["integrity"], "ok")

        cfg = load_config(self.ws)
        tracks = active_role_tracks(cfg)
        self.assertIn("B 端 / 企业级产品", tracks)
        self.assertEqual(classify_city("上海·浦东新区张江", cfg), "上海")
        self.assertEqual(classify_city("支持居家办公", cfg), "远程 / 混合")
        self.assertEqual(classify_city("苏州工业园区", cfg), "苏州工业园区")

        # Verify standard subdirectories exist
        for sub in ("profile", "jobs", "resumes", "interviews/sessions", "distill/_cache/md", "board", "control/receipts"):
            self.assertTrue((self.ws / sub).is_dir())

    def test_secret_isolation_and_loopback_guard(self) -> None:
        init_workspace(self.ws)
        cfg = load_config(self.ws)

        # Reject inline api_key in config.json
        bad_cfg = json.loads(json.dumps(cfg))
        bad_cfg["ai_providers"]["deepseek_api"]["api_key"] = "demo-inline-should-fail"
        with self.assertRaises(CoreError) as ctx:
            save_config(self.ws, bad_cfg)
        self.assertEqual(ctx.exception.code, "secret_in_config")

        # Reject non-loopback host
        bad_host = json.loads(json.dumps(cfg))
        bad_host["server"]["host"] = "0.0.0.0"
        with self.assertRaises(CoreError) as ctx2:
            save_config(self.ws, bad_host)
        self.assertEqual(ctx2.exception.code, "insecure_host")

        # Secret stored in .env only
        env_var = "DEMO_TEST_API_KEY"
        os.environ.pop(env_var, None)
        set_secret(self.ws, env_var, "sk-demo-val-123456")
        self.assertEqual(resolve_secret(self.ws, env_var), "sk-demo-val-123456")
        self.assertEqual(mask_secret("sk-demo-val-123456"), "sk-...3456")
        self.assertNotIn("sk-demo-val-123456", (self.ws / "config.json").read_text(encoding="utf-8"))

    def test_mask_and_url_sanitization(self) -> None:
        fake_phone = "138" + "0013" + "8000"
        fake_mail = "demo.user" + "@" + "example.test"
        cleaned = clean_text(f"联系 {fake_phone} 或 {fake_mail} 入会密码:998877")
        self.assertIn("[PHONE]", cleaned)
        self.assertIn("[EMAIL]", cleaned)
        self.assertNotIn(fake_phone, cleaned)
        self.assertNotIn(fake_mail, cleaned)
        self.assertNotIn("998877", cleaned)

        raw_url = "https://jobs.example.test/detail/999?jobId=42&securityId=secret123&utm_source=abc"
        safe = sanitize_url(raw_url)
        self.assertIn("jobId=42", safe)
        self.assertNotIn("securityId", safe)
        self.assertNotIn("utm_source", safe)
        self.assertEqual(
            canonicalize_url("https://JOBS.example.test/detail/999/?b=2&a=1&token=xyz"),
            "https://jobs.example.test/detail/999?a=1&b=2",
        )

    def test_backup_workspace_consistency_and_excludes_secrets(self) -> None:
        init_workspace(self.ws)
        set_secret(self.ws, "DEMO_SECRET_KEY", "val-999999")
        engine = OfferPilotEngine(self.ws)
        engine.upsert_job(
            company="示例科技",
            title="后端研发工程师",
            source_url="https://jobs.example.test/p/1001",
            location="北京·海淀",
        )

        out_dir = Path(self._tmp.name) / "backup-01"
        res = backup_workspace(self.ws, out_dir)
        self.assertEqual(res["integrity"], "ok")
        self.assertEqual(res["job_count"], 1)
        self.assertFalse((out_dir / ".env").exists())
        manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
        self.assertIn("board/tracker.sqlite3", manifest["files"])
        self.assertNotIn(".env", manifest["files"])

        # Verify backed-up SQLite is readable and passes integrity_check
        conn = sqlite3.connect(str(out_dir / "board" / "tracker.sqlite3"))
        try:
            self.assertEqual(conn.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0], 1)
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
