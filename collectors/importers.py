"""Read user-provided job records locally. No URL is fetched."""
from __future__ import annotations

import csv
from collections.abc import Iterable
import io
import json
from pathlib import Path
import posixpath
import re
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET
import zipfile
import zlib

from core.mask import clean_text, sanitize_url
from core.models import CoreError


_ALIASES = {
    "company": ("公司", "公司名称", "企业", "企业名称", "单位", "招聘单位"),
    "title": ("岗位", "职位", "岗位名称", "职位名称", "job_title", "position"),
    "source_url": ("链接", "原站链接", "岗位链接", "职位链接", "投递链接", "网址", "url", "link"),
    "channel": ("渠道", "平台", "来源", "platform", "source"),
    "platform_job_id": ("平台职位id", "岗位id", "职位id", "job_id"),
    "location": ("地点", "城市", "工作地点", "地区", "city"),
    "salary_text": ("薪资", "月薪", "薪酬", "待遇", "salary"),
    "role_track": ("岗位方向", "方向", "track"),
    "jd_body": ("岗位描述", "职位描述", "岗位职责", "岗位职责正文", "jd", "description"),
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


def _check_header(header: Iterable[str]) -> None:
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


_MAX_UPLOAD = 5 * 1024 * 1024
_MAX_XML = 16 * 1024 * 1024
_MAX_ROWS = 5000


class _XlsxTreeBuilder(ET.TreeBuilder):
    """Reject entity declarations and excessive element counts before building a tree."""

    def __init__(self):
        super().__init__()
        self.remaining = 400_000

    def doctype(self, name, pubid, system):
        raise CoreError("invalid_import", "Excel XML 不允许包含 DTD")

    def start(self, tag, attrs):
        self.remaining -= 1
        if self.remaining < 0:
            raise CoreError("invalid_import", "Excel XML 节点过多")
        return super().start(tag, attrs)


def _xlsx_xml(archive: zipfile.ZipFile, name: str, root: str) -> ET.Element:
    with archive.open(name) as part:
        data = part.read(_MAX_XML + 1)
    if len(data) > _MAX_XML:
        raise CoreError("invalid_import", "Excel XML 超过 16 MiB")
    element = ET.fromstring(data, parser=ET.XMLParser(target=_XlsxTreeBuilder()))
    if element.tag.split("}")[-1] != root:
        raise CoreError("invalid_import", "Excel XML 结构无效")
    return element


def _first_sheet(archive: zipfile.ZipFile, names: set[str]) -> str:
    book, rels = "xl/workbook.xml", "xl/_rels/workbook.xml.rels"
    if book not in names or rels not in names:
        return "xl/worksheets/sheet1.xml"
    sheet = _xlsx_xml(archive, book, "workbook").find("{*}sheets/{*}sheet")
    if sheet is None:
        raise CoreError("invalid_import", "Excel 缺少工作表")
    rel_id = next((v for k, v in sheet.attrib.items() if k.split("}")[-1] == "id"), None)
    for rel in _xlsx_xml(archive, rels, "Relationships").findall("{*}Relationship"):
        if rel_id and rel.get("Id") == rel_id:
            target = posixpath.normpath(posixpath.join("xl", rel.get("Target", ""))).lstrip("/")
            if (rel.get("TargetMode", "Internal") != "Internal"
                    or not target.startswith("xl/worksheets/") or not target.lower().endswith(".xml")):
                raise CoreError("invalid_import", "Excel 工作表引用无效")
            return target
    return "xl/worksheets/sheet1.xml"


def _rich_text(element: ET.Element) -> str:
    # Preserve rich text runs without including phonetic annotations.
    return "".join(node.text or "" for node in element.iterfind("{*}t")) + "".join(
        node.text or "" for node in element.iterfind("{*}r/{*}t")
    )


def _xlsx_value(cell: ET.Element, strings: list[str]) -> str:
    kind = cell.get("t")
    if kind == "inlineStr":
        inline = cell.find("{*}is")
        return _rich_text(inline) if inline is not None else ""
    value = cell.findtext("{*}v", default="")
    if kind == "s":
        index = int(value)
        if not 0 <= index < len(strings):
            raise CoreError("invalid_import", "Excel 共享字符串索引无效")
        return strings[index]
    if kind == "b":
        return {"1": "TRUE", "0": "FALSE", "true": "TRUE", "false": "FALSE"}[value]
    # Text and numbers use the stored value. Never evaluate formulas.
    return value


def _column_number(ref: str) -> int:
    match = re.fullmatch(r"([A-Za-z]{1,3})[1-9][0-9]{0,6}", ref)
    if not match:
        raise CoreError("invalid_import", "Excel 单元格引用无效")
    column = 0
    for letter in match[1].upper():
        column = column * 26 + ord(letter) - ord("A") + 1
    return column


def _xlsx_records(sheet: ET.Element, strings: list[str]) -> list[dict[str, str]]:
    table = sheet.find("{*}sheetData")
    if table is None:
        raise CoreError("invalid_import", "Excel 工作表缺少数据区域")
    header = None
    rows = []
    remaining = _MAX_XML  # Repeated shared strings can expand far beyond XML size.
    for number, row in enumerate(table.iterfind("{*}row"), 1):
        if number > _MAX_ROWS:
            raise CoreError("invalid_import", "Excel 工作表超过 5000 行（含表头）")
        cells = {}
        column = 0
        for cell in row.iterfind("{*}c"):
            ref = cell.get("r")
            column = _column_number(ref) if ref else column + 1
            if column > 16384 or column in cells:
                raise CoreError("invalid_import", "Excel 列号超限或重复")
            value = _xlsx_value(cell, strings)
            remaining -= len(value)
            if remaining < 0:
                raise CoreError("invalid_import", "Excel 展开后的单元格内容过大")
            cells[column] = value
        if not any(value.strip() for value in cells.values()):
            continue
        if header is None:
            _check_header(cells.values())
            header = {col: key for col, key in cells.items() if _field(key)}
        else:
            rows.append(input_record({key: cells.get(col, "") for col, key in header.items()}))
    return rows


def parse_xlsx_bytes(data: bytes) -> list[dict[str, str]]:
    """Read the first sheet in memory, without extracting ZIP entries to disk."""
    if len(data) > _MAX_UPLOAD:
        raise CoreError("invalid_import", "Excel 文件超过 5 MiB")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = archive.infolist()
            names = set(archive.namelist())
            if len(names) != len(entries) or any(
                info.flag_bits & 1 or info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                for info in entries
            ):
                raise CoreError("invalid_import", "Excel 文件包含重复、加密或不支持的压缩条目")
            xml_size = sum(
                info.file_size for info in entries if info.filename.lower().endswith((".xml", ".rels"))
            )
            if xml_size > _MAX_XML:
                raise CoreError("invalid_import", "Excel XML 解压总量超过 16 MiB")
            name = _first_sheet(archive, names)
            strings = []
            if "xl/sharedStrings.xml" in names:
                shared = _xlsx_xml(archive, "xl/sharedStrings.xml", "sst")
                strings = [_rich_text(si) for si in shared.iterfind("{*}si")]
                del shared
            return _xlsx_records(_xlsx_xml(archive, name, "worksheet"), strings)
    except (zipfile.BadZipFile, zlib.error, OSError, EOFError, RuntimeError, LookupError,
            ValueError, ET.ParseError) as exc:
        raise CoreError("invalid_import", "Excel 文件损坏或格式无效，请提供有效的 .xlsx 文件") from exc


def parse_xlsx_file(path: Path) -> list[dict[str, str]]:
    try:
        with path.expanduser().open("rb") as source:
            data = source.read(_MAX_UPLOAD + 1)
    except OSError as exc:
        raise CoreError("unavailable", "无法读取本地 Excel 文件，请检查路径") from exc
    return parse_xlsx_bytes(data)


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
            # Preserve section headings in pasted descriptions.
            body.append(line if label[1].strip() == "岗位职责" else label[2])
        elif name:
            if name != "source_url":
                data[name] = label[2]
        else:
            body.append(line)
    data["jd_body"] = "\n".join(body)
    data.update({k: v for k, v in explicit.items() if v})
    return input_record(data)


def _parse_txt(text: str) -> list[dict[str, str]]:
    return [parse_manual_entry(text)] if text.strip() else []


_PARSERS = {
    "jsonl": parse_jsonl_text, "json": parse_json_text,
    "csv": parse_csv_text, "md": parse_markdown_table, "txt": _parse_txt,
}


def _format(fmt: str) -> str:
    key = fmt.strip().lower().lstrip(".")
    if key == "markdown":
        return "md"
    if key != "xlsx" and key not in _PARSERS:
        raise CoreError("invalid_request", "导入格式须为 xlsx、jsonl、json、csv、md 或 txt")
    return key


def detect_format(path: str | Path) -> str:
    return _format(Path(path).suffix)


def load_records_from_file(path: str | Path, fmt: str | None = None) -> list[dict[str, str]]:
    key = _format(fmt) if fmt else detect_format(path)
    if key == "xlsx":
        return parse_xlsx_file(Path(path))
    try:
        text = Path(path).expanduser().read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as exc:
        raise CoreError("unavailable", "无法读取本地导入文件，请检查路径与 UTF-8 编码") from exc
    return _PARSERS[key](text)


def load_records_from_bytes(filename: str, data: bytes, fmt: str | None = None) -> list[dict[str, str]]:
    """Use the uploaded filename only for format detection, never for filesystem access."""
    if len(data) > _MAX_UPLOAD:
        raise CoreError("invalid_import", "上传文件超过 5 MiB")
    key = _format(fmt) if fmt else detect_format(filename)
    if key == "xlsx":
        return parse_xlsx_bytes(data)
    try:
        text = data.decode("utf-8-sig")
    except UnicodeError as exc:
        raise CoreError("invalid_import", "上传文本须使用 UTF-8 编码") from exc
    return _PARSERS[key](text)
