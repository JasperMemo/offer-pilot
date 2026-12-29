"""Synthetic offline feeds and isolated workspaces only."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from collectors.importers import (
    FIELDS, detect_format, load_records_from_file, parse_csv_text, parse_json_text,
    parse_jsonl_text, parse_manual_entry, parse_markdown_table,
)
from collectors.normalizer import (
    import_file_to_workspace, normalize_and_filter, parse_salary_k, render_shortlist_markdown,
)
from core.config import DEFAULT_CONFIG, ENV_MONITOR_ONLY, init_workspace
from core.engine import OfferPilotEngine
from core.models import CoreError

JOB = {"company": "示例科技", "title": "虚拟岗位"}
LINK = "https://jobs.example.test/101"
READY = (
    "岗位职责：负责虚拟实验室的模拟数据分析与合成样本整理，维护虚构项目的演示看板。\n"
    "任职要求：能够使用示例数据编写自动化测试，能够清晰说明演示流程并整理虚拟实验结果。"
)
OTHER = READY.replace("模拟数据分析", "示例报表生成")


class ParserTests(unittest.TestCase):
    def test_json_and_jsonl_share_schema(self):
        row = dict(JOB, platform_job_id=123, notes=None, uid="ignored", focused=True)
        line = json.dumps(row)
        data = parse_jsonl_text("\ufeff\n" + line + "\n\n" + line)
        self.assertEqual(data, parse_json_text(json.dumps([row, row])))
        self.assertEqual(data, parse_json_text(json.dumps({"items": [row, row]})))
        self.assertEqual(set(data[0]), set(FIELDS))
        self.assertEqual(data[0]["platform_job_id"], "123")
        self.assertEqual(data[0]["channel"], "manual")
        self.assertEqual(data[0]["notes"], "")

    def test_malformed_input_has_no_silent_empty_results(self):
        for parser, data in (
            (parse_json_text, "{}"), (parse_json_text, "[1]"),
            (parse_jsonl_text, "{}\ninvalid"), (parse_json_text, '[{"company": []}]'),
            (parse_csv_text, "公司,岗位,职位"), (parse_csv_text, "公司,岗位\n甲,乙,丙"),
            (parse_markdown_table, "这是一段说明"), (parse_markdown_table, "公司|岗位\n---|---\n甲|乙|丙"),
        ):
            with self.subTest(parser=parser, data=data), self.assertRaises(CoreError):
                parser(data)
        with self.assertRaisesRegex(CoreError, "第 3 行"):
            parse_jsonl_text("{}\n\ninvalid")

    def test_csv_bom_quoted_multiline_jd_and_aliases(self):
        data = parse_csv_text(
            "\ufeff公司,岗位,地点,薪资,链接,JD,渠道,职位ID,方向,备注,邀约编号\n"
            f'示例科技,虚拟岗位,张江,10-15K,{LINK},"演示,内容\n第二行",示例渠道,001,测试,合成,IN101'
        )
        self.assertEqual(data, [dict(
            JOB, location="张江", salary_text="10-15K", source_url=LINK, jd_body="演示,内容\n第二行",
            channel="示例渠道", platform_job_id="001", role_track="测试", notes="合成", inbound_id="IN101",
        )])
        self.assertEqual(parse_csv_text("Company,Job Title,URL\n示例科技,虚拟岗位," + LINK)[0]["title"], JOB["title"])

    def test_markdown_multiple_tables_and_escaped_cells(self):
        rows = parse_markdown_table(
            "# 演示\n\n| 公司 | 岗位 | 链接 | JD |\n|:---|---:|:---:|---|\n"
            f"| 示例科技 | 虚拟\\|岗位 | [职位]({LINK}?utm_source=demo) | 演示<br/>内容 |\n\n"
            "company | title\n--- | ---\n合成科技 | 合成岗位\n"
        )
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["source_url"], LINK)
        self.assertEqual(rows[0]["title"], "虚拟|岗位")
        self.assertEqual(rows[0]["jd_body"], "演示\n内容")
        self.assertEqual(rows[1]["company"], "合成科技")

    def test_manual_paste_and_explicit_arguments(self):
        entry = parse_manual_entry(
            f"公司：示例科技\n岗位：原岗位\n链接：{LINK}?sid=demo。\n地点: 远程\nJD：演示正文\n第二行",
            title="虚拟岗位", notes="手动录入",
        )
        self.assertEqual(entry["company"], JOB["company"])
        self.assertEqual(entry["title"], JOB["title"])
        self.assertEqual(entry["source_url"], LINK)
        self.assertEqual(entry["location"], "远程")
        self.assertEqual(entry["jd_body"], "演示正文\n第二行")
        self.assertEqual(parse_manual_entry(LINK, **JOB)["jd_body"], "")
        self.assertEqual(parse_manual_entry("岗位职责：演示")["jd_body"], "岗位职责：演示")

    def test_format_detection_and_override(self):
        self.assertEqual(detect_format("jobs.MARKDOWN"), "md")
        self.assertEqual(detect_format("jobs.JSONL"), "jsonl")
        with self.assertRaises(CoreError):
            detect_format("jobs.txt")
        with tempfile.TemporaryDirectory() as root:
            file = Path(root) / "sample.txt"
            with self.assertRaises(CoreError) as ctx:
                load_records_from_file(file, "csv")
            self.assertEqual(ctx.exception.code, "unavailable")
            file.write_text("公司,岗位\n示例科技,虚拟岗位", encoding="utf-8-sig")
            self.assertEqual(load_records_from_file(file, "CSV")[0]["title"], JOB["title"])


class RuleTests(unittest.TestCase):
    def test_source_url_and_strong_identifiers(self):
        records = [
            dict(JOB, source_url="https://JOBS.example.test/101/?b=2&sid=demo&a=1#demo"),
            dict(JOB, channel="board", platform_job_id="j1", source_url=LINK + "?a=1&b=2", location="张江"),
            dict(JOB, channel="board", platform_job_id="j1", source_url=LINK + "/alt", jd_body=READY),
            dict(JOB, channel="second", platform_job_id="j1"),
            dict(JOB, source_url=LINK + "/other"), JOB, JOB,
        ]
        items = normalize_and_filter(records, DEFAULT_CONFIG)
        self.assertEqual(len(items), 5)
        first = items[0]
        self.assertEqual(first["source_url"], "https://JOBS.example.test/101/?b=2&a=1")
        self.assertEqual(first["canonical_url"], LINK + "?a=1&b=2")
        self.assertEqual(first["channel"], "board")
        self.assertEqual(first["city_group"], "上海")
        self.assertEqual(first["jd_body"], READY)
        self.assertEqual(first["jd_source_ref"], LINK + "/alt")
        self.assertNotIn("platform_job_id", records[0])

    def test_conflicting_identity_is_reported(self):
        with self.assertRaises(CoreError) as ctx:
            normalize_and_filter([
                dict(JOB, source_url=LINK, platform_job_id="a"),
                dict(JOB, source_url=LINK + "/other", platform_job_id="b"),
                dict(JOB, source_url=LINK, platform_job_id="b"),
            ], {})
        self.assertEqual(ctx.exception.code, "conflict")

    def test_text_sanitization_and_markdown_escaping(self):
        entry = dict(JOB, title="甲|乙\n<示例>", source_url="javascript:demo",
                     notes=f"会议密码：abcd {LINK}?session=demo")
        item = normalize_and_filter([entry], {})[0]
        self.assertEqual(item["source_url"], "")
        self.assertNotIn("session=", item["notes"])
        self.assertNotIn("abcd", item["notes"])
        md = render_shortlist_markdown([item])
        self.assertIn(r"甲\|乙 &lt;示例&gt;", md)
        self.assertNotIn("javascript:", md)
        self.assertEqual(len(md.splitlines()), 5)
        with self.assertRaises(CoreError):
            normalize_and_filter([dict(JOB, platform_job_id="会议密码：abcd")], {})

    def test_salary_ranges_have_monthly_units(self):
        for text, expected in (
            ("15K–45K·13薪", (15, 45)), ("1.5~2万/月", (15, 20)),
            ("8千至1.5万", (8, 15)), ("12,000-18000元", (12, 18)),
            ("30-50万/年", None), ("300-500元/天", None), ("20-10K", None), ("面议", None),
        ):
            with self.subTest(text=text):
                self.assertEqual(parse_salary_k(text), expected)

    def test_soft_risks_across_duplicate_records(self):
        config = {
            "profile_preset": "demo",
            "presets": {"demo": {"risk_keywords": ["跨区轮岗"], "salary_floor_k": 18}},
            "city_groups": {"示例城市": ["示例区"]},
        }
        items = normalize_and_filter([
            dict(JOB, source_url=LINK, location="示例区", salary_text="5-15k"),
            dict(JOB, source_url=LINK, company="示例人力资源", notes="跨区轮岗、劳务派遣、外包"),
            dict(JOB, notes="长期驻外"),
        ], config)
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]["city_group"], "示例城市")
        reasons = " ".join(items[0]["risk_reasons"])
        for signal in ("人力资源", "劳务派遣", "外包", "跨区轮岗", "跨度", "底线"):
            self.assertIn(signal, reasons)
        self.assertEqual(items[1]["risk_reasons"], [])


class ImportTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ws = Path(tmp.name) / "ws"
        self.file = Path(tmp.name) / "feed.jsonl"
        self.row = dict(JOB, source_url=LINK + "?utm_source=demo", channel="demo", platform_job_id="p1")

    def run_import(self, *records, **kwargs):
        self.file.write_text("".join(json.dumps(row) + "\n" for row in records), encoding="utf-8")
        return import_file_to_workspace(self.ws, self.file, **kwargs)

    def test_workspace_export_repeat_and_backfill(self):
        summary = self.run_import(self.row, dict(self.row, jd_body=READY, notes="外包"), dict(JOB, source_url=LINK + "/2"))
        self.assertEqual((summary["total"], summary["deduped"], summary["created"]), (3, 2, 2))
        self.assertEqual(summary["coverage_status"], "partial")
        self.assertEqual(summary["jd_filled"], 1)
        self.assertEqual(summary["risk_flagged"], 1)
        md = self.ws / "jobs" / "shortlist.md"
        self.assertEqual(summary["shortlist_path"], str(md))
        text = md.read_text(encoding="utf-8")
        self.assertIn("外包", text)
        self.assertIn(LINK, text)
        self.assertNotIn("utm_source", text)
        self.assertNotIn(READY, text)
        rows = [json.loads(line) for line in md.with_suffix(".jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len(rows), 2)
        engine = OfferPilotEngine(self.ws)
        jd = engine.jd_get(rows[0]["id"])
        self.assertEqual((jd["status"], jd["source"], jd["body"]), ("ready", "feed", READY))
        repeat = self.run_import(dict(self.row, jd_body=READY, location="张江"), write_shortlist=False)
        self.assertEqual((repeat["created"], repeat["updated"], repeat["jd_filled"]), (0, 1, 0))
        self.assertEqual(repeat["coverage_status"], "complete")
        self.assertEqual(engine.get_job_detail(rows[0]["id"])["job"]["location"], "张江")
        self.assertEqual(md.read_text(encoding="utf-8"), text)

    def test_ready_body_and_pending_conflict_are_preserved(self):
        init_workspace(self.ws)
        engine = OfferPilotEngine(self.ws)
        uid = engine.upsert_job(**self.row)["job"]["id"]
        engine.jd_put(uid, body=READY, revision=0, source="user")
        partial = self.run_import(dict(self.row, jd_body="片段"))
        self.assertEqual(partial["jd_filled"], 0)
        self.assertEqual(engine.jd_get(uid)["status"], "ready")
        exported = json.loads((self.ws / "jobs" / "shortlist.jsonl").read_text(encoding="utf-8"))
        self.assertEqual((exported["id"], exported["jd_status"]), (uid, "ready"))
        self.assertNotIn("jd_body", exported)
        conflict = self.run_import(dict(self.row, jd_body=OTHER))
        self.assertEqual(conflict["jd_conflicts"], 1)
        jd = engine.jd_get(uid)
        self.assertEqual((jd["status"], jd["body"], jd["conflict"]["body"]), ("conflict", READY, OTHER))
        self.run_import(dict(self.row, jd_body=OTHER + "补充"))
        self.assertEqual(engine.jd_get(uid), jd)

    def test_same_batch_jd_disagreement(self):
        summary = self.run_import(dict(self.row, jd_body=READY), dict(self.row, jd_body=OTHER))
        self.assertEqual((summary["created"], summary["jd_filled"], summary["jd_conflicts"]), (1, 1, 1))
        self.assertEqual(summary["coverage_status"], "partial")

    def test_preview_and_monitor_create_nothing(self):
        with patch.dict(os.environ, {ENV_MONITOR_ONLY: "1"}):
            preview = self.run_import(self.row, self.row, dry_run=True)
            self.assertEqual((preview["deduped"], preview["created"]), (1, 0))
            self.assertIsNone(preview["shortlist_path"])
            with self.assertRaises(CoreError) as ctx:
                self.run_import(self.row)
            self.assertEqual(ctx.exception.code, "monitor_only_blocked")
        self.assertFalse(self.ws.exists())

    def test_preview_reads_workspace_config_without_touching_engine(self):
        self.ws.mkdir()
        config = {"profile_preset": "demo", "presets": {"demo": {"risk_keywords": ["合成信号"]}}}
        (self.ws / "config.json").write_text(json.dumps(config), encoding="utf-8")
        with patch("collectors.normalizer.OfferPilotEngine") as engine:
            result = self.run_import(dict(self.row, notes="合成信号"), dry_run=True)
            engine.assert_not_called()
        self.assertEqual(result["risk_flagged"], 1)
        self.assertEqual([p.name for p in self.ws.iterdir()], ["config.json"])

    def test_invalid_batch_is_rejected_before_writing(self):
        with self.assertRaises(CoreError):
            self.run_import(self.row, {"title": "缺失公司"})
        self.assertFalse(self.ws.exists())

    def test_empty_and_export_opt_out(self):
        summary = self.run_import(write_shortlist=False)
        self.assertEqual(summary["coverage_status"], "empty")
        self.assertEqual(summary["total"], 0)
        self.assertFalse((self.ws / "jobs" / "shortlist.md").exists())
        self.assertFalse((self.ws / "jobs" / "shortlist.jsonl").exists())
