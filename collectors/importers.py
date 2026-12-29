"""Read user-provided job records locally. No URL is fetched."""
from __future__ import annotations

import csv
import io
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from core.mask import clean_text, sanitize_url
from core.models import CoreError


_ALIASES = {
    "company": ("公司", "公司名称", "企业", "企业名称"),
    "title": ("岗位", "职位", "岗位名称", "职位名称", "job_title", "position"),
    "source_url": ("链接", "原站链接", "岗位链接", "职位链接", "url", "link"),
    "channel": ("渠道", "平台", "来源", "platform", "source"),
    "platform_job_id": ("平台职位id", "岗位id", "职位id", "job_id"),
    "location": ("地点", "城市", "工作地点", "地区", "city"),
    "salary_text": ("薪资", "月薪", "薪酬", "salary"),
    "role_track": ("岗位方向", "方向", "track"),
    "jd_body": ("岗位描述", "职位描述", "岗位职责正文", "jd", "description"),
    "notes": ("备注", "说明", "note"),
    "inbound_id": ("邀约编号", "邀约id", "来信编号"),
}
FIELDS = tuple(_ALIASES)
_COLUMNS = {key: field for field, names in _ALIASES.items() for key in (field, *names)}
_URL = re.compile(r"""https?://[^\s<>"'，。；、）】]+""", re.I)


def _field(key: str) -> str | None:
    return _COLUMNS.get(key.strip().casefold().replace(" ", "_"))


def safe_link(url: str) -> str:
    """Keep the direct URL, excluding embedded credentials and tracking data."""
    safe = sanitize_url(url)
    if not safe or urlsplit(safe).username is not None:
        return ""
    return safe


def _clean(value: str) -> str:
    # A pasted JD or note can itself contain a tracking URL.
    return clean_text(_URL.sub(lambda m: safe_link(m.group()), value)).strip()


def input_record(row: dict, where: str = "岗位") -> dict[str, str]:
    """Project onto the supported fields only. Never pass through IDs or state."""
    if not isinstance(row, dict):
        raise CoreError("invalid_request", f"{where}应为 JSON 对象")
    record = dict.fromkeys(FIELDS, "")
    for key, value in row.items():
        name = _field(key)
        if not name or value is None:
            continue
        if not isinstance(value, (str, int, float)) or isinstance(value, bool):
            raise CoreError("invalid_request", f"{where}的 {name} 应为文本或数字")
        raw = str(value).strip()
        record[name] = safe_link(raw) if name == "source_url" else _clean(raw)
        if name in ("channel", "platform_job_id") and record[name] != raw:
            # Two sensitive identifiers can mask to the same placeholder.
            raise CoreError("invalid_request", f"{where}的 {name} 含敏感内容或控制字符，请更换标识")
    record["channel"] = record["channel"] or "manual"
    return record


def _json(text: str, where: str):
    try:
        return json.loads(text)
    except ValueError as exc:
        raise CoreError("invalid_request", f"{where}的 JSON 格式无效") from exc


def parse_jsonl_text(text: str) -> list[dict[str, str]]:
    rows = []
    for n, line in enumerate(text.lstrip("\ufeff").splitlines(), 1):
        if line.strip():
            where = f"第 {n} 行"
            rows.append(input_record(_json(line, where), where))
    return rows


def parse_json_text(text: str) -> list[dict[str, str]]:
    data = _json(text.lstrip("\ufeff"), "输入文件")
    if isinstance(data, dict):
        data = data.get("items")
    if not isinstance(data, list):
        raise CoreError("invalid_request", "JSON 应为数组或包含 items 数组的对象")
    return [input_record(row, f"第 {n} 项") for n, row in enumerate(data, 1)]


def _check_header(header: list[str]) -> None:
    fields = [name for key in header if (name := _field(key))]
    if not {"company", "title"}.issubset(fields) or len(fields) != len(set(fields)):
        raise CoreError("invalid_request", "表头须包含公司和岗位，且字段不可重复")


def parse_csv_text(text: str) -> list[dict[str, str]]:
    reader = csv.reader(io.StringIO(text.lstrip("\ufeff"), newline=""), strict=True)
    rows = []
    header = None
    try:
        for cells in reader:
            if not cells or (len(cells) == 1 and not cells[0].strip()):
                continue
            if header is None:
                header = cells
                _check_header(header)
            elif len(cells) != len(header):
                raise CoreError("invalid_request", f"CSV 第 {reader.line_num} 行列数与表头不符")
            else:
                rows.append(input_record(dict(zip(header, cells))))
    except csv.Error as exc:
        raise CoreError("invalid_request", f"CSV 第 {reader.line_num} 行格式无效") from exc
    return rows


def _cells(line: str) -> list[str]:
    line = line.strip().removeprefix("|")
    if not line.endswith(r"\|"):
        line = line.removesuffix("|")
    return [s.strip().replace(r"\|", "|") for s in re.split(r"(?<!\\)\|", line)]


def parse_markdown_table(text: str) -> list[dict[str, str]]:
    lines = text.lstrip("\ufeff").splitlines()
    rows = []
    found = False
    for i in range(1, len(lines)):
        if "|" not in lines[i] or "|" not in lines[i - 1]:
            continue
        separator = _cells(lines[i])
        if not all(re.fullmatch(r":?-+:?", cell) for cell in separator):
            continue
        header = _cells(lines[i - 1])
        if not {"company", "title"}.issubset(map(_field, header)):
            continue
        _check_header(header)
        if len(separator) != len(header):
            raise CoreError("invalid_request", f"Markdown 第 {i + 1} 行分隔符列数有误")
        found = True
        for j in range(i + 1, len(lines)):
            if "|" not in lines[j]:
                break
            cells = _cells(lines[j])
            if len(cells) != len(header):
                raise CoreError("invalid_request", f"Markdown 第 {j + 1} 行列数与表头不符")
            row = dict(zip(header, cells))
            for key, value in row.items():
                if _field(key) == "source_url":
                    match = _URL.search(value)
                    if match:
                        row[key] = match.group().removesuffix(")") if "](" in value else match.group()
                elif _field(key) == "jd_body":
                    row[key] = re.sub(r"<br\s*/?>", "\n", value, flags=re.I)
            rows.append(input_record(row))
    if text.strip() and not found:
        raise CoreError("invalid_request", "未找到包含公司、岗位列的 Markdown 表格")
    return rows


def parse_manual_entry(
    url_or_text: str, *, company: str = "", title: str = "", channel: str = "",
    platform_job_id: str = "", location: str = "", salary_text: str = "",
    role_track: str = "", jd_body: str = "", notes: str = "", inbound_id: str = "",
    source_url: str = "",
) -> dict[str, str]:
    """Extract the first URL and labelled lines. Keep unlabelled prose as JD."""
    explicit = {
        "company": company, "title": title, "channel": channel,
        "platform_job_id": platform_job_id, "location": location, "salary_text": salary_text,
        "role_track": role_track, "jd_body": jd_body, "notes": notes,
        "inbound_id": inbound_id, "source_url": source_url,
    }
    data = {}
    body = []
    match = _URL.search(url_or_text)
    if match:
        data["source_url"] = match.group().rstrip(".,;)]")
        url_or_text = url_or_text[:match.start()] + url_or_text[match.end():]
    for line in url_or_text.splitlines():
        label = re.match(r"^\s*([^:：]+)[:：]\s*(.*)$", line)
        name = _field(label[1]) if label else None
        if name == "jd_body":
            body.append(label[2])
        elif name:
            if name != "source_url":
                data[name] = label[2]
        else:
            body.append(line)
    data["jd_body"] = "\n".join(body)
    data.update({k: v for k, v in explicit.items() if v})
    return input_record(data)


_PARSERS = {
    "jsonl": parse_jsonl_text, "json": parse_json_text,
    "csv": parse_csv_text, "md": parse_markdown_table,
}


def _format(fmt: str) -> str:
    key = fmt.strip().lower().lstrip(".")
    if key == "markdown":
        return "md"
    if key not in _PARSERS:
        raise CoreError("invalid_request", "导入格式须为 jsonl、json、csv 或 md")
    return key


def detect_format(path: str | Path) -> str:
    return _format(Path(path).suffix)


def load_records_from_file(path: str | Path, fmt: str | None = None) -> list[dict[str, str]]:
    parser = _PARSERS[_format(fmt) if fmt else detect_format(path)]
    try:
        text = Path(path).expanduser().read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as exc:
        raise CoreError("unavailable", "无法读取本地导入文件，请检查路径与 UTF-8 编码") from exc
    return parser(text)
