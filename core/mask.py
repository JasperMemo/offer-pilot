"""Privacy sanitization helpers for logs, summaries, sync queue, and URLs.

Strips phone numbers, personal emails, inline secrets, and sensitive URL query
parameters before data enters shared summaries or sync queues.
"""
from __future__ import annotations

import re
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

PHONE_RE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
SECRET_KV_RE = re.compile(
    r"(?i)\b(cookie|authorization|api[_-]?key|access[_-]?token|password|passwd|secret|token)\s*[:=]\s*([^\s,;\"']{8,})"
)
MEETING_PASS_RE = re.compile(r"(?i)(入会密码|会议密码|passcode|pwd)\s*[:：=]?\s*[A-Za-z0-9]{4,12}")
SENSITIVE_QUERY_KEYS = frozenset({
    "securityid",
    "token",
    "access_token",
    "auth",
    "cookie",
    "session",
    "sessionid",
    "sid",
    "sig",
    "signature",
    "ka",
    "lid",
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "spm",
    "pwd",
    "passcode",
})


def clean_text(text: str, max_len: int | None = None) -> str:
    """Return a sanitized single-or-multiline string with sensitive tokens masked."""
    if not isinstance(text, str):
        text = str(text or "")
    cleaned = text.replace("\r\n", "\n").replace("\r", "\n")
    cleaned = PHONE_RE.sub("[PHONE]", cleaned)
    cleaned = EMAIL_RE.sub("[EMAIL]", cleaned)
    cleaned = SECRET_KV_RE.sub(r"\1=[REDACTED]", cleaned)
    cleaned = MEETING_PASS_RE.sub(r"\1:[REDACTED]", cleaned)
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", cleaned)
    if max_len is not None and len(cleaned) > max_len:
        cleaned = cleaned[:max_len]
    return cleaned


def clean_value(value: Any) -> Any:
    """Recursively sanitize nested JSON-compatible structures."""
    if isinstance(value, str):
        return clean_text(value)
    if isinstance(value, list):
        return [clean_value(item) for item in value]
    if isinstance(value, dict):
        return {str(k): clean_value(v) for k, v in value.items()}
    return value


def sanitize_url(url: str) -> str:
    """Strip sensitive tracking/auth query parameters while keeping direct job links."""
    raw = (url or "").strip()
    if not raw:
        return ""
    try:
        parts = urlsplit(raw)
    except ValueError:
        return ""
    if parts.scheme.lower() not in ("http", "https") or not parts.netloc:
        return ""
    kept = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=False)
        if k.lower() not in SENSITIVE_QUERY_KEYS
    ]
    return urlunsplit((parts.scheme.lower(), parts.netloc, parts.path, urlencode(kept), ""))


def canonicalize_url(url: str) -> str:
    """Produce a normalized deduplication key without overwriting source_url."""
    safe = sanitize_url(url)
    if not safe:
        return ""
    parts = urlsplit(safe)
    path = parts.path.rstrip("/") or "/"
    query_pairs = sorted(parse_qsl(parts.query, keep_blank_values=False))
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), path, urlencode(query_pairs), ""))
