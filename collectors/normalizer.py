"""Rule-based shortlist and local, engine-mediated workspace imports."""
from __future__ import annotations

from collections.abc import Iterable
from html import escape
import json
from pathlib import Path
import re
from typing import Any
from urllib.parse import quote

from collectors.importers import FIELDS, input_record, load_records_from_bytes, load_records_from_file, safe_link
from core.config import classify_city, is_monitor_only, load_config, resolve_workspace_path
from core.engine import OfferPilotEngine, classify_jd_body
from core.mask import canonicalize_url, clean_text, clean_value
from core.models import CoreError, UID_RE


_AMOUNT = r"(\d+(?:\.\d+)?)\s*([kK千万元]?)"
_RANGE = re.compile(_AMOUNT + r"\s*[-~—–－～至到]\s*" + _AMOUNT)
_SCALE = {"k": 1, "千": 1, "万": 10, "元": 0.001}
_AGENCY = ("人力资源", "劳务派遣", "外包", "猎头", "代招")
_PREVIEW_FIELDS = (
    "company", "title", "location", "city_group", "salary_text", "channel",
    "source_url", "jd_status", "risk_reasons",
)


def parse_salary_k(salary_text: str) -> tuple[float, float] | None:
    """Parse a monthly range in thousands. Do not infer annual or daily pay."""
    text = (salary_text or "").replace(",", "")
    if re.search(r"年薪|年包|日薪|时薪|周薪|[/每]\s*[年日天时周]|万年", text):
        return None
    match = _RANGE.search(text)
    if not match:
        return None
    lo, left, hi, right = match.groups()
    if not (left or right) and float(lo) < 1000:
        return None
    low = float(lo) * _SCALE[(left or right or "元").lower()]
    high = float(hi) * _SCALE[(right or left or "元").lower()]
    return (low, high) if 0 < low <= high else None


def _risks(row: dict, keywords: list[str], floor: float) -> list[str]:
    text = "\n".join(row[k] for k in ("company", "title", "jd_body", "notes", "salary_text")).casefold()
    reasons = [f"疑似代招或外包（{word}）" for word in _AGENCY if word in text]
    for word in keywords:
        if word and word.casefold() in text and word not in _AGENCY:
            reasons.append(f"预设关键词「{word}」")
    salary = parse_salary_k(row["salary_text"])
    if salary:
        low, high = salary
        if high >= low * 3:
            reasons.append(f"薪资跨度较大（{low:g}–{high:g}K），需确认定级")
        if high < floor:
            reasons.append(f"薪资上限 {high:g}K 低于底线 {floor:g}K")
    return reasons


def _groups(records: Iterable[dict]) -> list[list[dict]]:
    """Index both strong identifiers, including those added by later rows."""
    groups = []
    by_url = {}
    by_platform = {}
    for index, raw in enumerate(records, 1):
        row = input_record(raw, f"第 {index} 项")
        # Truncating identifiers as display text could merge unrelated jobs.
        if len(row["channel"]) > 40 or len(row["platform_job_id"]) > 80:
            raise CoreError("invalid_request", f"第 {index} 项的渠道或平台职位 ID 过长")
        if UID_RE.fullmatch(row["inbound_id"].lower()):
            raise CoreError("invalid_request", f"第 {index} 项的邀约编号占用了岗位主键格式")
        url = canonicalize_url(row["source_url"])
        key = (row["channel"], row["platform_job_id"])
        url_group = by_url.get(url)
        pid_group = by_platform.get(key)
        if url_group and pid_group and url_group is not pid_group:
            raise CoreError("conflict", f"第 {index} 项的链接与平台职位 ID 分别指向不同岗位，请核对")
        group = url_group or pid_group
        if group is None:
            group = []
            groups.append(group)
        group.append(row)
        if url:
            by_url[url] = group
        if row["platform_job_id"]:
            by_platform[key] = group
    return groups


def normalize_and_filter(records: Iterable[dict], config: dict) -> list[dict[str, Any]]:
    """Keep each unique job, annotating risks without deciding for the user."""
    preset = config.get("presets", {}).get(config.get("profile_preset", "general_tech"), {})
    words = preset.get("risk_keywords", [])
    if not isinstance(words, list) or not all(isinstance(word, str) for word in words):
        raise CoreError("invalid_config", "risk_keywords 应为关键词数组")
    keywords = [clean_text(k).strip() for k in words]
    try:
        floor = float(preset.get("salary_floor_k", config.get("salary_floor_k", 0)) or 0)
    except (ValueError, TypeError) as exc:
        raise CoreError("invalid_config", "salary_floor_k 应为月薪千元数") from exc
    items = []
    for group in _groups(records):
        item = group[0].copy()
        reasons = []
        ready = {}
        partial, partial_ref = "", ""
        for row in group:
            if not item["platform_job_id"] and row["platform_job_id"]:
                item["channel"] = row["channel"]
            for field in FIELDS:
                if not item[field]:
                    item[field] = row[field]
            reasons.extend(_risks(row, keywords, floor))
            status, body = classify_jd_body(row["jd_body"])
            if status == "ready":
                ready.setdefault(body, row["source_url"])
            elif status == "partial" and len(body) > len(partial):
                partial, partial_ref = body, row["source_url"]
        if not item["company"] or not item["title"]:
            raise CoreError("invalid_request", f"去重后第 {len(items) + 1} 项缺少公司或岗位")
        item["canonical_url"] = canonicalize_url(item["source_url"])
        item["city_group"] = classify_city(item["location"], config)
        item["risk_reasons"] = list(dict.fromkeys(reasons))
        item["salary_k"] = parse_salary_k(item["salary_text"])
        item["jd_body"] = next(iter(ready), partial)
        item["jd_source_ref"] = ready.get(item["jd_body"], partial_ref)
        item["jd_status"] = "ready" if ready else "partial" if partial else "missing"
        if len(ready) > 1:
            item["jd_status"] = "conflict"
            item["jd_alternatives"] = list(ready.items())[1:]
        items.append(item)
    return items


def _cell(value: str) -> str:
    text = escape(" ".join(value.split()), quote=False)
    return re.sub(r"([\\|*_\[\]])", r"\\\1", text) or "未提供"


def render_shortlist_markdown(items: Iterable[dict]) -> str:
    lines = [
        "# 岗位短名单", "",
        "| 公司 | 岗位 | 渠道 | 城市 | 薪资 | JD 状态 | 风险提示 | 原站链接 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for item in items:
        fields = ("company", "title", "channel", "city_group", "salary_text", "jd_status")
        cells = [_cell(item.get(k, "")) for k in fields]
        cells.append(_cell("；".join(item.get("risk_reasons", [])) or "—"))
        url = quote(safe_link(item.get("source_url", "")), safe=":/?&=%+;,@!$~-._")
        cells.append(f"[查看]({url})" if url else "未提供")
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


def _export(workspace: Path, items: list[dict]) -> str:
    jobs = workspace / "jobs"
    jobs.mkdir(parents=True, exist_ok=True)
    markdown = jobs / "shortlist.md"
    with (jobs / "shortlist.jsonl").open("w", encoding="utf-8") as output:
        for item in items:
            # Keep one source of truth. Consumers use id + jd_get for the actual JD,
            # especially when a partial feed differs from an existing ready body.
            entry = {k: v for k, v in item.items() if k not in ("jd_body", "jd_source_ref", "jd_alternatives")}
            output.write(json.dumps(entry, ensure_ascii=False) + "\n")
    markdown.write_text(render_shortlist_markdown(items), encoding="utf-8")
    return str(markdown)


def _upsert(engine: OfferPilotEngine, item: dict, summary: dict) -> None:
    result = engine.upsert_job(**{k: item[k] for k in FIELDS if k != "jd_body"})
    summary["created" if result["created"] else "updated"] += 1
    job = result["job"]
    item["id"] = job["id"]
    item["jd_status"] = job["jd_status"]
    if not item["jd_body"]:
        return
    jd = engine.jd_get(job["id"])
    first = (item["jd_body"], item["jd_source_ref"])
    for body, ref in (first, *item.get("jd_alternatives", [])):
        if jd["status"] == "conflict":
            # Preserve the first pending proposal until the user resolves it.
            break
        before = jd["revision"]
        jd = engine.jd_put(
            job["id"], body=body, revision=before, source="feed", source_ref=ref
        )
        if jd["revision"] != before:
            if jd["status"] == "conflict":
                summary["jd_conflicts"] += 1
            else:
                summary["jd_filled"] += 1
    item["jd_status"] = jd["status"]


def _import_root(workspace: str | Path, dry_run: bool) -> Path:
    if not dry_run and is_monitor_only():
        raise CoreError("monitor_only_blocked", "只读监控模式禁止导入，请使用 dry_run", status_code=403)
    return resolve_workspace_path(workspace)


def _import_records(
    root: Path, records: list[dict[str, str]], *, dry_run: bool, write_shortlist: bool,
    include_preview: bool = False,
) -> dict[str, Any]:
    """Validate the whole batch before writing. Dry runs never open the database."""
    items = normalize_and_filter(records, load_config(root))
    summary = {
        "total": len(records), "deduped": len(items), "duplicates": len(records) - len(items),
        "created": 0, "updated": 0, "jd_filled": 0, "jd_conflicts": 0,
        "risk_flagged": sum(bool(item["risk_reasons"]) for item in items),
        "shortlist_path": None, "dry_run": dry_run,
    }
    if dry_run and include_preview:
        summary["preview_items"] = [
            clean_value({key: item[key] for key in _PREVIEW_FIELDS}) for item in items[:50]
        ]
    if not dry_run:
        engine = OfferPilotEngine(root, auto_init=True)
        for item in items:
            _upsert(engine, item, summary)
        if write_shortlist:
            summary["shortlist_path"] = _export(root, items)
    summary["coverage_status"] = (
        "empty" if not items else
        "partial" if any(item["jd_status"] != "ready" for item in items) else "complete"
    )
    return summary


def import_file_to_workspace(
    workspace: str | Path, file_path: str | Path, *, fmt: str | None = None,
    dry_run: bool = False, write_shortlist: bool = True,
) -> dict[str, Any]:
    root = _import_root(workspace, dry_run)
    records = load_records_from_file(file_path, fmt)
    return _import_records(root, records, dry_run=dry_run, write_shortlist=write_shortlist)


def import_bytes_to_workspace(
    workspace: str | Path, *, filename: str, data: bytes, fmt: str | None = None,
    dry_run: bool = False, write_shortlist: bool = True,
) -> dict[str, Any]:
    """Preview or commit an uploaded batch without saving the source file."""
    root = _import_root(workspace, dry_run)
    records = load_records_from_bytes(filename, data, fmt)
    return _import_records(
        root, records, dry_run=dry_run, write_shortlist=write_shortlist, include_preview=True,
    )
