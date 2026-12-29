"""Core domain enums, error types, time formatting, and UID helpers."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import re
from typing import Any

UID_RE = re.compile(r"^[a-f0-9]{10}$")
ALIAS_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9:_-]{1,63}$")

MAIN_STATES: tuple[str, ...] = (
    "待决定",
    "沟通中",
    "准备简历",
    "已发简历",
    "面试中",
    "Offer与谈薪",
    "已结束",
)

JD_STATUSES: tuple[str, ...] = ("missing", "partial", "ready", "conflict")
JD_SOURCES: tuple[str, ...] = ("user", "user_image", "feed", "mail", "platform", "task")
RESUME_STATUSES: tuple[str, ...] = ("unknown", "preparing", "ready", "sent_unknown", "sent_known")
INTERVIEW_STATES: tuple[str, ...] = (
    "准备中",
    "待定时间",
    "已约",
    "已面试",
    "通过",
    "未通过",
    "已取消",
    "已结束",
)
HIGH_RISK_KINDS: frozenset[str] = frozenset({
    "change_time",
    "cancel_interview",
    "close_job",
    "resolve_conflict",
})
MANUAL_TODO_KINDS: tuple[str, ...] = ("decide", "reply", "send_resume", "follow_up")
ALL_TODO_KINDS: tuple[str, ...] = (
    "decide",
    "reply",
    "send_resume",
    "provide_jd",
    "confirm_time",
    "attend",
    "review_offer",
    "follow_up",
    "change_time",
    "cancel_interview",
    "close_job",
    "resolve_conflict",
)

DEFAULT_TZ = timezone(timedelta(hours=8))


class CoreError(Exception):
    """Structured domain error mapped cleanly to CLI exit codes and HTTP status."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        status_code: int = 400,
        data: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.data = data

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "error": {
                "code": self.code,
                "message": self.message,
            }
        }
        if self.data is not None:
            payload["data"] = self.data
        return payload


def now_iso(tz: timezone = DEFAULT_TZ) -> str:
    """Return an ISO-8601 timestamp with explicit timezone offset."""
    return datetime.now(tz).isoformat(timespec="seconds")


def make_uid(seed: str) -> str:
    """Generate a deterministic 10-char lowercase hex canonical UID from a seed."""
    normalized = (seed or "").strip().lower()
    if not normalized:
        raise CoreError("invalid_request", "生成岗位主键缺少有效种子")
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:10]


def normalize_alias(value: str) -> str:
    """Normalize an incoming alias or canonical UID."""
    if not isinstance(value, str):
        return ""
    text = value.strip()
    if not text or len(text) > 64:
        return ""
    if re.fullmatch(r"[A-Fa-f0-9]{10}", text):
        return text.lower()
    if re.fullmatch(r"(?i)in\d{1,6}", text):
        return text.upper()
    if ALIAS_RE.fullmatch(text):
        return text
    return ""


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def compute_main_state(
    *,
    closed: bool = False,
    offer_active: bool = False,
    interview_active: bool = False,
    sent: bool = False,
    resume_status: str = "unknown",
    contacted: bool = False,
) -> str:
    """Derive the unique main job state in strict top-down priority order."""
    if closed:
        return "已结束"
    if offer_active:
        return "Offer与谈薪"
    if interview_active:
        return "面试中"
    if sent or resume_status in ("sent_unknown", "sent_known"):
        return "已发简历"
    if resume_status in ("preparing", "ready"):
        return "准备简历"
    if contacted:
        return "沟通中"
    return "待决定"
