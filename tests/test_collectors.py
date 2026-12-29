"""Synthetic offline feeds and isolated workspaces only."""
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from collectors.importers import (
    FIELDS, detect_format, load_records_from_bytes, load_records_from_file, parse_csv_text,
    parse_json_text, parse_jsonl_text, parse_manual_entry, parse_markdown_table,
    parse_xlsx_bytes, parse_xlsx_file,
)
from collectors.normalizer import (
    import_bytes_to_workspace, import_file_to_workspace, normalize_and_filter,
    parse_salary_k, render_shortlist_markdown,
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
SHEET_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
HEADER = '<row><c r="A1" t="str"><v>单位</v></c><c r="C1" t="str"><v>岗位</v></c></row>'
JOB_ROW = '<row><c r="A2" t="str"><v>示例科技</v></c><c r="C2" t="str"><v>虚拟岗位</v></c></row>'


def _archive(entries):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    return output.getvalue()


def _xlsx(rows, shared="", *, sheet="sheet1.xml", extra=None):
    path = f"xl/worksheets/{sheet}"
    parts = {"xl/workbook.xml": "sheet.main", path: "worksheet"}
    rels = f'<Relationship Id="rId1" Type="{REL_NS}/worksheet" Target="worksheets/{sheet}"/>'
    entries = {
        "_rels/.rels": (
            f'<Relationships xmlns="{PKG_NS}"><Relationship Id="rId1" '
            f'Type="{REL_NS}/officeDocument" Target="xl/workbook.xml"/></Relationships>'
        ),
        "xl/workbook.xml": (
            f'<workbook xmlns="{SHEET_NS}" xmlns:r="{REL_NS}"><sheets>'
            '<sheet name="示例岗位" sheetId="1" r:id="rId1"/></sheets></workbook>'
        ),
        path: f'<worksheet xmlns="{SHEET_NS}"><sheetData>{rows}</sheetData></worksheet>',
    }
    if shared:
        entries["xl/sharedStrings.xml"] = f'<sst xmlns="{SHEET_NS}">{shared}</sst>'
        parts["xl/sharedStrings.xml"] = "sharedStrings"
        rels += f'<Relationship Id="rId2" Type="{REL_NS}/sharedStrings" Target="sharedStrings.xml"/>'
    entries["xl/_rels/workbook.xml.rels"] = f'<Relationships xmlns="{PKG_NS}">{rels}</Relationships>'
    entries["[Content_Types].xml"] = (
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        + "".join(
            f'<Override PartName="/{name}" ContentType="application/vnd.openxmlformats-officedocument.'
            f'spreadsheetml.{kind}+xml"/>' for name, kind in parts.items()
        ) + "</Types>"
    )
    return _archive({**entries, **(extra or {})})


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
        self.assertEqual(detect_format("jobs.txt"), "txt")
        self.assertEqual(detect_format("jobs.XLSX"), "xlsx")
        with self.assertRaises(CoreError):
            detect_format("jobs.xls")
        with tempfile.TemporaryDirectory() as root:
            file = Path(root) / "sample.txt"
            with self.assertRaises(CoreError) as ctx:
                load_records_from_file(file, "csv")
            self.assertEqual(ctx.exception.code, "unavailable")
            file.write_text("公司,岗位\n示例科技,虚拟岗位", encoding="utf-8-sig")
            self.assertEqual(load_records_from_file(file, "CSV")[0]["title"], JOB["title"])

    def test_text_uploads_with_bom_and_explicit_format(self):
        for ext, text in (
            ("csv", "公司,岗位\n示例科技,虚拟岗位"),
            ("md", "单位|职位\n---|---\n示例科技|虚拟岗位"),
            ("json", json.dumps([JOB])),
            ("jsonl", json.dumps(JOB)),
            ("txt", "公司：示例科技\n岗位：虚拟岗位"),
        ):
            with self.subTest(ext=ext):
                data = text.encode("utf-8-sig")
                expected = [parse_manual_entry("", **JOB)]
                self.assertEqual(load_records_from_bytes("../jobs." + ext, data), expected)
                self.assertEqual(load_records_from_bytes("jobs", data, ext), expected)
        with self.assertRaises(CoreError) as ctx:
            load_records_from_bytes("jobs.csv", b"\xff")
        self.assertEqual(ctx.exception.code, "invalid_import")


class XlsxTests(unittest.TestCase):
    def test_campus_sheet_shared_inline_rich_sparse_and_cached_values(self):
        shared = (
            "<si><t>招聘单位</t></si><si><t>岗位名称</t></si>"
            "<si><r><t>示例</t></r><r><t>科技</t></r><rPh sb=\"0\" eb=\"1\"><t>忽略</t></rPh></si>"
        )
        data = _xlsx(
            '<row/><row><c r="A1" t="s"><v>0</v></c><c r="C1" t="s"><v>1</v></c>'
            '<c r="D1" t="inlineStr"><is><t>工作地点</t></is></c><c t="str"><v>待遇</v></c>'
            '<c r="G1" t="str"><v>投递链接</v></c><c r="H1" t="str"><v>岗位职责</v></c>'
            '<c r="Z1" t="str"><v>来源</v></c><c r="AA1" t="str"><v>备注</v></c></row>'
            '<row><c r="A2" t="s"><v>2</v></c><c r="B2"><v>123</v></c>'
            '<c r="C2" t="inlineStr"><is><r><t>虚拟</t></r><r><t>岗位</t></r></is></c>'
            '<c r="E2"><f>6000*2</f><v>12000</v></c>'
            f'<c r="G2" t="str"><v>{LINK}?sid=demo</v></c>'
            '<c r="H2" t="inlineStr"><is><t>合成说明</t></is></c>'
            '<c r="Z2" t="str"><v>校招</v></c><c r="AA2" t="b"><v>1</v></c></row>',
            shared, sheet="sheet7.xml", extra={"xl/worksheets/sheet1.xml": "<worksheet/>"},
        )
        expected = parse_csv_text(
            "招聘单位,岗位名称,工作地点,待遇,投递链接,岗位职责,来源,备注\n"
            f"示例科技,虚拟岗位,,12000,{LINK},合成说明,校招,TRUE"
        )
        self.assertEqual(parse_xlsx_bytes(data), expected)
        self.assertEqual(expected[0], parse_manual_entry(
            "", **JOB, salary_text="12000", source_url=LINK, jd_body="合成说明", channel="校招", notes="TRUE",
        ))

    def test_fallback_sheet_and_local_file(self):
        header = HEADER.replace("单位", "Company").replace("岗位", "Job Title")
        data = _archive({
            "xl/worksheets/sheet1.xml": f"<worksheet><sheetData>{header}{JOB_ROW}</sheetData></worksheet>"
        })
        expected = [parse_manual_entry("", **JOB)]
        with tempfile.TemporaryDirectory() as root:
            file = Path(root) / "sheet.XLSX"
            file.write_bytes(data)
            self.assertEqual(parse_xlsx_file(file), expected)
            self.assertEqual(load_records_from_file(file), expected)
            self.assertEqual(load_records_from_file(file, "xlsx"), expected)
        self.assertEqual(load_records_from_bytes("upload.bin", data, ".XLSX"), expected)

    def test_malformed_and_oversized_workbooks(self):
        for problem, data in (
            ("invalid zip", b"broken"),
            ("truncated", _xlsx(HEADER)[:-12]),
            ("missing sheet", _archive({"xl/workbook.xml": "<workbook/>"})),
            ("invalid xml", _xlsx("<row>")),
            ("external sheet", _xlsx(HEADER, extra={
                "xl/_rels/workbook.xml.rels": (
                    '<Relationships><Relationship Id="rId1" TargetMode="External" '
                    'Target="worksheets/sheet1.xml"/></Relationships>'
                ),
            })),
            ("DTD", _archive({"xl/worksheets/sheet1.xml": "<!DOCTYPE worksheet><worksheet><sheetData/></worksheet>"})),
            ("invalid index", _xlsx(HEADER + '<row><c t="s"><v>-1</v></c></row>', "<si><t>示例</t></si>")),
            ("invalid reference", _xlsx(HEADER + '<row><c r="XFE2"><v>1</v></c></row>')),
            ("row cap", _xlsx(HEADER + "<row/>" * 5000)),
            ("upload cap", _xlsx(HEADER).ljust(5 * 1024 * 1024 + 1, b" ")),
            ("zip bomb", _xlsx(HEADER, extra={"xl/styles.xml": b" " * (16 * 1024 * 1024)})),
            ("expanded strings", _xlsx(
                HEADER + '<row><c r="B2" t="s"><v>0</v></c></row>' * 1025,
                "<si><t>" + "甲" * 16384 + "</t></si>",
            )),
        ):
            with self.subTest(problem=problem):
                with self.assertRaises(CoreError) as ctx:
                    parse_xlsx_bytes(data)
                self.assertEqual(ctx.exception.code, "invalid_import")

    def test_xlsx_checks_required_and_duplicate_aliases(self):
        for header in (HEADER.replace("岗位", "备注"), HEADER.replace("</row>", '<c t="str"><v>职位</v></c></row>')):
            with self.assertRaisesRegex(CoreError, "表头"):
                parse_xlsx_bytes(_xlsx(header))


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

    def test_excel_upload_preview_commit_and_backfill(self):
        data = _xlsx(
            '<row><c t="str"><v>单位</v></c><c t="str"><v>职位</v></c><c t="str"><v>网址</v></c>'
            '<c t="str"><v>城市</v></c><c t="str"><v>职位描述</v></c><c t="str"><v>备注</v></c></row>'
            '<row><c t="str"><v>示例科技</v></c><c t="str"><v>虚拟岗位</v></c>'
            f'<c t="str"><v>{LINK}?utm_source=demo</v></c><c t="str"><v>张江</v></c></row>'
            f'<row><c r="C3" t="str"><v>{LINK}</v></c><c r="E3" t="str"><v>{READY}</v></c>'
            '<c t="str"><v>外包，合成备注</v></c></row>'
        )
        upload = {"filename": "sheet.xlsx", "data": data}
        with patch.dict(os.environ, {ENV_MONITOR_ONLY: "1"}):
            preview = import_bytes_to_workspace(self.ws, **upload, dry_run=True)
            self.assertEqual((preview["total"], preview["deduped"], preview["duplicates"]), (2, 1, 1))
            self.assertEqual((preview["risk_flagged"], preview["created"]), (1, 0))
            self.assertEqual(preview["preview_items"], [dict(
                JOB, source_url=LINK, location="张江", city_group="上海", salary_text="", channel="manual",
                jd_status="ready", risk_reasons=["疑似代招或外包（外包）"],
            )])
            with self.assertRaises(CoreError) as ctx:
                import_bytes_to_workspace(self.ws, **upload)
            self.assertEqual(ctx.exception.code, "monitor_only_blocked")
        self.assertFalse(self.ws.exists())
        result = import_bytes_to_workspace(self.ws, **upload)
        self.assertNotIn("preview_items", result)
        self.assertEqual((result["created"], result["jd_filled"]), (1, 1))
        exported = json.loads((self.ws / "jobs" / "shortlist.jsonl").read_text(encoding="utf-8"))
        self.assertEqual(OfferPilotEngine(self.ws).jd_get(exported["id"])["body"], READY)
        repeat = import_bytes_to_workspace(self.ws, **upload, write_shortlist=False)
        self.assertEqual((repeat["created"], repeat["updated"], repeat["jd_filled"]), (0, 1, 0))
        self.assertIsNone(repeat["shortlist_path"])

    def test_upload_preview_limit_and_masking(self):
        data = json.dumps([dict(JOB, title=f"虚拟岗位{i} 会议密码：abcd") for i in range(51)]).encode()
        preview = import_bytes_to_workspace(self.ws, filename="upload", data=data, fmt="json", dry_run=True)
        self.assertEqual(preview["deduped"], 51)
        self.assertEqual(len(preview["preview_items"]), 50)
        self.assertNotIn("abcd", str(preview))
        self.assertFalse(self.ws.exists())

    def test_workspace_export_repeat_and_backfill(self):
        summary = self.run_import(self.row, dict(self.row, jd_body=READY, notes="外包"), dict(JOB, source_url=LINK + "/2"))
        self.assertEqual((summary["total"], summary["deduped"], summary["created"]), (3, 2, 2))
        self.assertEqual(summary["coverage_status"], "partial")
        self.assertEqual(summary["jd_filled"], 1)
        self.assertEqual(summary["risk_flagged"], 1)
        md = (self.ws / "jobs" / "shortlist.md").resolve()
        self.assertEqual(Path(summary["shortlist_path"]).resolve(), md)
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
