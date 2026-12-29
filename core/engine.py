"""OfferPilot core state machine engine.

Implements:
- Anti-mismerge job identity & alias resolution
- Unified 4-state JD storage (`missing`, `partial`, `ready`, `conflict`)
- 7-state main job state machine with optimistic version locking & request_id idempotency
- Manual + derived todos with non-resurrection event-key dispositions
- 3-state high-risk change confirmation proposals (`open`, `pending_apply`, `apply_failed`)
- Pure local incremental sync queue (`sync_pull` / `sync_ack`) with monitor-only guard
"""
from __future__ import annotations

from contextlib import contextmanager
import json
from pathlib import Path
import re
import secrets
import sqlite3
from typing import Any, Iterator

from core.config import (
    WorkspacePaths,
    classify_city,
    init_workspace,
    is_monitor_only,
    load_config,
)
from core.db import connect, initialize_database
from core.mask import canonicalize_url, clean_text, clean_value, sanitize_url
from core.models import (
    HIGH_RISK_KINDS,
    JD_SOURCES,
    MANUAL_TODO_KINDS,
    RESUME_STATUSES,
    UID_RE,
    CoreError,
    compute_main_state,
    make_uid,
    normalize_alias,
    now_iso,
    sha256_text,
)

MAX_JD_LENGTH = 50_000
URL_ONLY_RE = re.compile(r"^https?://\S+$", re.I)
TRUNC_MARKERS = ("...", "…", "已截断", "展开全部", "查看全部", "更多职位", "登录查看", "内容截断")
DUTY_RE = re.compile(
    r"岗位职责|工作职责|职位描述|工作内容|岗位描述|职责描述|主要职责|你将负责|你负责|负责|responsibilities|what you will do",
    re.I,
)
REQ_RE = re.compile(
    r"任职要求|岗位要求|任职资格|职位要求|技能要求|能力要求|任职条件|加分项|我们希望你|岗位条件|要求|requirements|qualifications",
    re.I,
)


def classify_jd_body(raw_body: str) -> tuple[str, str]:
    """Normalize JD text and classify it as `missing`, `partial`, or `ready`."""
    cleaned = clean_text(raw_body, max_len=MAX_JD_LENGTH)
    lines = [line.rstrip() for line in cleaned.split("\n")]
    body = "\n".join(lines).strip()
    if not body or URL_ONLY_RE.fullmatch(body):
        return "missing", body
    compact_len = len(re.sub(r"\s+", "", body))
    if compact_len < 60:
        return "partial", body
    if any(body.endswith(marker) for marker in TRUNC_MARKERS):
        return "partial", body
    has_duty = bool(DUTY_RE.search(body))
    has_req = bool(REQ_RE.search(body))
    if (has_duty and has_req) or compact_len >= 160:
        return "ready", body
    return "partial", body


def _payload_hash(payload: dict[str, Any]) -> str:
    return sha256_text(json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")))


class OfferPilotEngine:
    """Single authoritative business engine for a given external `<WORKSPACE>`."""

    def __init__(self, workspace: str | Path, *, auto_init: bool = False) -> None:
        self.workspace = Path(workspace).expanduser().resolve()
        self.paths = WorkspacePaths(self.workspace)
        if auto_init and not self.paths.db_file.is_file():
            init_workspace(self.workspace)
        elif self.paths.db_file.is_file():
            initialize_database(self.paths.db_file)
        self.config = load_config(self.workspace)

    def _require_writable(self, op_name: str) -> None:
        if is_monitor_only():
            raise CoreError(
                "monitor_only_blocked",
                f"当前处于只读监控模式（OFFER_PILOT_MONITOR_ONLY=1），禁止执行写操作：{op_name}",
                status_code=403,
            )

    @contextmanager
    def _read_conn(self) -> Iterator[sqlite3.Connection]:
        conn = connect(self.paths.db_file, read_only=True)
        try:
            yield conn
        finally:
            conn.close()

    @contextmanager
    def _write_tx(self) -> Iterator[sqlite3.Connection]:
        conn = connect(self.paths.db_file, read_only=False)
        try:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.execute("COMMIT")
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    # ------------------------------------------------------------------ aliases
    def resolve_uid(self, conn: sqlite3.Connection, ident: str) -> str | None:
        """Resolve a canonical UID or verified alias to canonical_uid (cycle-safe)."""
        current = normalize_alias(ident)
        if not current:
            return None
        seen: set[str] = set()
        while True:
            if current in seen:
                raise CoreError("alias_cycle", "岗位别名映射存在循环，已停止解析", status_code=409)
            seen.add(current)
            row = conn.execute(
                "SELECT canonical_uid FROM job_alias WHERE alias = ?",
                (current,),
            ).fetchone()
            if row is None:
                return current
            target = str(row["canonical_uid"] or "")
            if not target or target == current:
                raise CoreError("alias_cycle", "岗位别名映射异常", status_code=409)
            current = target

    def add_alias(self, alias: str, canonical_uid: str, *, source: str = "manual") -> dict[str, Any]:
        """Register an alias; refuses cycles, missing targets, and silent rebinding."""
        self._require_writable("add_alias")
        key = normalize_alias(alias)
        target = normalize_alias(canonical_uid)
        if not key or not target or not UID_RE.fullmatch(target):
            raise CoreError("invalid_request", "别名或主岗位编号格式无效")
        if key == target:
            raise CoreError("invalid_request", "别名不能指向自身")
        with self._write_tx() as conn:
            resolved_target = self.resolve_uid(conn, target)
            if not resolved_target or conn.execute(
                "SELECT 1 FROM jobs WHERE uid = ?", (resolved_target,)
            ).fetchone() is None:
                raise CoreError("not_found", f"主岗位不存在：{canonical_uid}", status_code=404)
            existing = conn.execute(
                "SELECT canonical_uid FROM job_alias WHERE alias = ?",
                (key,),
            ).fetchone()
            if existing is not None:
                if existing["canonical_uid"] == resolved_target:
                    return {"alias": key, "canonical_uid": resolved_target, "created": False}
                raise CoreError(
                    "conflict",
                    f"别名 {key} 已指向 {existing['canonical_uid']}，禁止静默改绑",
                    status_code=409,
                )
            if conn.execute("SELECT 1 FROM jobs WHERE uid = ?", (key,)).fetchone() is not None:
                raise CoreError(
                    "conflict",
                    f"编号 {key} 已是独立主岗位，不能直接作为别名指向其他岗位",
                    status_code=409,
                )
            # Cycle check from resolved_target
            cursor = resolved_target
            visited: set[str] = set()
            while True:
                if cursor == key or cursor in visited:
                    raise CoreError("alias_cycle", "别名映射会形成循环", status_code=409)
                visited.add(cursor)
                nxt = conn.execute(
                    "SELECT canonical_uid FROM job_alias WHERE alias = ?",
                    (cursor,),
                ).fetchone()
                if nxt is None:
                    break
                cursor = str(nxt["canonical_uid"])
            conn.execute(
                "INSERT INTO job_alias(alias, canonical_uid, source, created_at) VALUES (?, ?, ?, ?)",
                (key, resolved_target, clean_text(source, max_len=60), now_iso()),
            )
            return {"alias": key, "canonical_uid": resolved_target, "created": True}

    # ------------------------------------------------------------ job & summary
    def _build_job_summary(self, conn: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
        uid = row["uid"]
        jd_row = conn.execute("SELECT status FROM job_jd WHERE uid = ?", (uid,)).fetchone()
        jd_status = str(jd_row["status"]) if jd_row else "missing"
        aliases = [
            str(r["alias"])
            for r in conn.execute("SELECT alias FROM job_alias WHERE canonical_uid = ?", (uid,)).fetchall()
        ]
        state = compute_main_state(
            closed=bool(row["closed"]),
            offer_active=bool(row["offer_active"]),
            interview_active=bool(row["interview_active"]),
            sent=bool(row["sent"]),
            resume_status=str(row["resume_status"] or "unknown"),
            contacted=bool(row["contacted"]),
        )
        city_group = classify_city(str(row["location"] or ""), self.config)
        discover = not bool(row["handled"]) and not bool(row["focused"]) and not bool(row["skipped"]) and not bool(row["closed"])
        search_parts = [
            uid,
            row["company"],
            row["title"],
            row["location"],
            city_group,
            row["channel"],
            row["inbound_id"],
            row["role_track"],
            row["notes"],
            row["next_step"],
            *aliases,
        ]
        search_text = clean_text(" ".join(str(p).strip() for p in search_parts if str(p or "").strip()))
        return {
            "id": uid,
            "version": int(row["version"]),
            "company": str(row["company"]),
            "title": str(row["title"]),
            "location": str(row["location"]),
            "city_group": city_group,
            "salary_text": str(row["salary_text"]),
            "channel": str(row["channel"]),
            "source_url": str(row["source_url"]),
            "inbound_id": str(row["inbound_id"]),
            "role_track": str(row["role_track"]),
            "focused": bool(row["focused"]),
            "skipped": bool(row["skipped"]),
            "discover": discover,
            "rank": row["rank"],
            "state": state,
            "next_step": str(row["next_step"]),
            "target": row["target"],
            "start": row["start"],
            "mode": str(row["mode"]),
            "jd_status": jd_status,
            "resume_status": str(row["resume_status"] or "unknown"),
            "match": str(row["match_summary"]),
            "risk": str(row["risk_summary"]),
            "aliases": aliases,
            "search_text": search_text,
        }

    def _enqueue_sync(
        self,
        conn: sqlite3.Connection,
        *,
        uid: str,
        event_type: str,
        job_version: int,
        summary: str,
        payload: dict[str, Any],
    ) -> None:
        event_id = f"ev_{secrets.token_hex(8)}"
        conn.execute(
            "INSERT INTO sync_queue(event_id, uid, event_type, job_version, summary, payload, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                event_id,
                uid,
                clean_text(event_type, max_len=64),
                int(job_version),
                clean_text(summary, max_len=200),
                json.dumps(clean_value(payload), ensure_ascii=False),
                now_iso(),
            ),
        )

    def _record_history(
        self,
        conn: sqlite3.Connection,
        uid: str,
        action: str,
        detail: dict[str, Any],
    ) -> None:
        conn.execute(
            "INSERT INTO job_history(uid, action, detail, created_at) VALUES (?, ?, ?, ?)",
            (uid, clean_text(action, max_len=64), json.dumps(clean_value(detail), ensure_ascii=False), now_iso()),
        )

    def upsert_job(
        self,
        *,
        company: str,
        title: str,
        source_url: str = "",
        channel: str = "manual",
        platform_job_id: str = "",
        location: str = "",
        salary_text: str = "",
        role_track: str = "",
        inbound_id: str = "",
        rank: int | None = None,
        notes: str = "",
        uid: str | None = None,
    ) -> dict[str, Any]:
        """Create or safely backfill a job without fuzzy company/title merging.

        Matching only happens via explicit `uid`, `(channel, platform_job_id)`,
        or `canonical_url`. Never merges purely by company + title.
        """
        self._require_writable("upsert_job")
        clean_company = clean_text(company, max_len=120).strip()
        clean_title = clean_text(title, max_len=160).strip()
        if not clean_company or not clean_title:
            raise CoreError("invalid_request", "公司名与岗位名称不能为空")

        safe_url = sanitize_url(source_url)
        canon_url = canonicalize_url(source_url)
        clean_channel = clean_text(channel or "manual", max_len=40).strip() or "manual"
        clean_pid = clean_text(platform_job_id, max_len=80).strip()
        clean_loc = clean_text(location, max_len=120).strip()
        clean_sal = clean_text(salary_text, max_len=80).strip()
        clean_track = clean_text(role_track, max_len=80).strip()
        clean_inbound = normalize_alias(inbound_id) if inbound_id else ""
        clean_notes = clean_text(notes, max_len=1000).strip()
        stamp = now_iso()

        with self._write_tx() as conn:
            existing = None
            if uid:
                resolved = self.resolve_uid(conn, uid)
                if resolved:
                    existing = conn.execute("SELECT * FROM jobs WHERE uid = ?", (resolved,)).fetchone()
            if existing is None and clean_pid:
                existing = conn.execute(
                    "SELECT * FROM jobs WHERE channel = ? AND platform_job_id = ?",
                    (clean_channel, clean_pid),
                ).fetchone()
            if existing is None and canon_url:
                existing = conn.execute(
                    "SELECT * FROM jobs WHERE canonical_url = ?",
                    (canon_url,),
                ).fetchone()

            if existing is not None:
                # Safe backfill only: never overwrite non-empty existing fields.
                target_uid = str(existing["uid"])
                updates: dict[str, Any] = {}
                for col, val in (
                    ("source_url", safe_url),
                    ("canonical_url", canon_url),
                    ("platform_job_id", clean_pid),
                    ("location", clean_loc),
                    ("salary_text", clean_sal),
                    ("role_track", clean_track),
                    ("inbound_id", clean_inbound),
                ):
                    if val and not str(existing[col] or "").strip():
                        updates[col] = val
                if updates:
                    updates["updated_at"] = stamp
                    set_clause = ", ".join(f"{k} = ?" for k in updates)
                    conn.execute(
                        f"UPDATE jobs SET {set_clause} WHERE uid = ?",
                        (*updates.values(), target_uid),
                    )
                    self._record_history(conn, target_uid, "backfill", {"fields": sorted(updates.keys())})
                if clean_inbound and clean_inbound != target_uid:
                    conn.execute(
                        "INSERT OR IGNORE INTO job_alias(alias, canonical_uid, source, created_at) "
                        "VALUES (?, ?, ?, ?)",
                        (clean_inbound, target_uid, clean_channel, stamp),
                    )
                row = conn.execute("SELECT * FROM jobs WHERE uid = ?", (target_uid,)).fetchone()
                return {"created": False, "job": self._build_job_summary(conn, row)}

            if uid and UID_RE.fullmatch(uid.lower()):
                new_uid = uid.lower()
            else:
                seed = canon_url or (f"{clean_channel}:{clean_pid}" if clean_pid else f"{clean_company}|{clean_title}|{secrets.token_hex(6)}")
                new_uid = make_uid(seed)
                while conn.execute("SELECT 1 FROM jobs WHERE uid = ?", (new_uid,)).fetchone() is not None:
                    new_uid = make_uid(f"{seed}|{secrets.token_hex(4)}")

            conn.execute(
                "INSERT INTO jobs("
                "uid, version, company, title, location, salary_text, channel, source_url, canonical_url, "
                "platform_job_id, inbound_id, rank, notes, role_track, created_at, updated_at"
                ") VALUES (?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    new_uid,
                    clean_company,
                    clean_title,
                    clean_loc,
                    clean_sal,
                    clean_channel,
                    safe_url,
                    canon_url,
                    clean_pid,
                    clean_inbound,
                    rank,
                    clean_notes,
                    clean_track,
                    stamp,
                    stamp,
                ),
            )
            conn.execute(
                "INSERT INTO job_jd(uid, status, body, source, source_ref, revision, updated_at) "
                "VALUES (?, 'missing', '', '', '', 0, ?)",
                (new_uid, stamp),
            )
            if clean_inbound and clean_inbound != new_uid:
                conn.execute(
                    "INSERT OR IGNORE INTO job_alias(alias, canonical_uid, source, created_at) "
                    "VALUES (?, ?, ?, ?)",
                    (clean_inbound, new_uid, clean_channel, stamp),
                )
            self._record_history(conn, new_uid, "created", {"channel": clean_channel})
            row = conn.execute("SELECT * FROM jobs WHERE uid = ?", (new_uid,)).fetchone()
            return {"created": True, "job": self._build_job_summary(conn, row)}

    def get_job_detail(self, ident: str) -> dict[str, Any]:
        with self._read_conn() as conn:
            uid = self.resolve_uid(conn, ident)
            if not uid:
                raise CoreError("invalid_request", "岗位编号格式无效")
            row = conn.execute("SELECT * FROM jobs WHERE uid = ?", (uid,)).fetchone()
            if row is None:
                raise CoreError("not_found", f"未找到岗位：{ident}", status_code=404)
            job = self._build_job_summary(conn, row)
            jd = self._read_jd_row(conn, uid)
            todos = self._list_job_todos(conn, uid)
            history = [
                {
                    "action": str(h["action"]),
                    "detail": json.loads(h["detail"] or "{}"),
                    "created_at": str(h["created_at"]),
                }
                for h in conn.execute(
                    "SELECT action, detail, created_at FROM job_history WHERE uid = ? ORDER BY id DESC LIMIT 50",
                    (uid,),
                ).fetchall()
            ]
            return {
                "job": job,
                "jd": jd,
                "todos": todos,
                "history": history,
            }

    def list_board(self) -> dict[str, Any]:
        with self._read_conn() as conn:
            rows = conn.execute("SELECT * FROM jobs ORDER BY updated_at DESC, uid ASC").fetchall()
            jobs = [self._build_job_summary(conn, row) for row in rows]
            todos: list[dict[str, Any]] = []
            for row in rows:
                todos.extend(self._list_job_todos(conn, str(row["uid"])))
            # Sort todos: high priority first, then earliest due, then no due.
            todos.sort(
                key=lambda t: (
                    0 if t["priority"] == "high" else 1,
                    0 if t["due"] else 1,
                    str(t["due"] or "9999"),
                    str(t["todo_id"]),
                )
            )
            acked_seq = int(conn.execute("SELECT acked_seq FROM sync_meta WHERE id = 1").fetchone()["acked_seq"])
            pending_sync = int(
                conn.execute("SELECT COUNT(*) FROM sync_queue WHERE seq > ?", (acked_seq,)).fetchone()[0]
            )
            return {
                "jobs": jobs,
                "todos": todos,
                "sync_pending_count": pending_sync,
            }

    # ------------------------------------------------------------------ JD CRUD
    def _read_jd_row(self, conn: sqlite3.Connection, uid: str) -> dict[str, Any]:
        row = conn.execute("SELECT * FROM job_jd WHERE uid = ?", (uid,)).fetchone()
        if row is None:
            return {
                "uid": uid,
                "status": "missing",
                "body": "",
                "source": "",
                "source_ref": "",
                "revision": 0,
                "received_at": None,
                "conflict": None,
            }
        conflict = None
        if str(row["status"]) == "conflict" and str(row["conflict_body"] or ""):
            conflict = {
                "body": str(row["conflict_body"]),
                "source": str(row["conflict_source"]),
                "source_ref": str(row["conflict_source_ref"]),
                "received_at": row["conflict_at"],
            }
        return {
            "uid": uid,
            "status": str(row["status"]),
            "body": str(row["body"]),
            "source": str(row["source"]),
            "source_ref": str(row["source_ref"]),
            "revision": int(row["revision"]),
            "received_at": row["received_at"],
            "conflict": conflict,
        }

    def jd_get(self, ident: str) -> dict[str, Any]:
        with self._read_conn() as conn:
            uid = self.resolve_uid(conn, ident)
            if not uid:
                raise CoreError("invalid_request", "岗位编号格式无效")
            if conn.execute("SELECT 1 FROM jobs WHERE uid = ?", (uid,)).fetchone() is None:
                raise CoreError("not_found", f"未找到岗位：{ident}", status_code=404)
            return self._read_jd_row(conn, uid)

    def jd_put(
        self,
        ident: str,
        *,
        body: str,
        revision: int,
        source: str,
        source_ref: str = "",
        replace: bool = False,
    ) -> dict[str, Any]:
        """Authoritative JD writer enforcing missing/partial/ready/conflict rules."""
        self._require_writable("jd_put")
        if source not in JD_SOURCES:
            raise CoreError("invalid_request", f"无效 JD 来源：{source}，合法值：{', '.join(JD_SOURCES)}")
        if replace and source not in ("user", "user_image"):
            raise CoreError("forbidden_replace", "仅本人明确提交（user / user_image）允许 replace=true 覆写正文", status_code=403)
        if not isinstance(revision, int) or revision < 0:
            raise CoreError("invalid_request", "revision 必须为非负整数")

        new_status, clean_body = classify_jd_body(body)
        new_sha = sha256_text(clean_body) if clean_body else ""
        clean_ref = clean_text(source_ref, max_len=240).strip()
        stamp = now_iso()

        with self._write_tx() as conn:
            uid = self.resolve_uid(conn, ident)
            if not uid:
                raise CoreError("invalid_request", "岗位编号格式无效")
            job_row = conn.execute("SELECT * FROM jobs WHERE uid = ?", (uid,)).fetchone()
            if job_row is None:
                raise CoreError("not_found", f"未找到岗位：{ident}", status_code=404)

            cur = conn.execute("SELECT * FROM job_jd WHERE uid = ?", (uid,)).fetchone()
            cur_rev = int(cur["revision"]) if cur else 0
            cur_status = str(cur["status"]) if cur else "missing"
            cur_body = str(cur["body"]) if cur else ""
            cur_sha = str(cur["body_sha256"]) if cur else ""

            if revision != cur_rev:
                raise CoreError(
                    "version_conflict",
                    f"JD 修订号冲突：期望 {cur_rev}，收到 {revision}",
                    status_code=409,
                    data={"jd": self._read_jd_row(conn, uid)},
                )

            # Same normalized text is strictly idempotent.
            if new_sha and new_sha == cur_sha:
                return self._read_jd_row(conn, uid)

            # Explicit user replacement clears any conflict and writes directly.
            if replace:
                next_rev = cur_rev + 1
                conn.execute(
                    "INSERT INTO job_jd(uid, status, body, source, source_ref, revision, received_at, "
                    "body_sha256, updated_at, prior_status, conflict_body, conflict_source, "
                    "conflict_source_ref, conflict_sha256, conflict_at, dismissed_sha256) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '', '', '', '', NULL, '') "
                    "ON CONFLICT(uid) DO UPDATE SET status=excluded.status, body=excluded.body, "
                    "source=excluded.source, source_ref=excluded.source_ref, revision=excluded.revision, "
                    "received_at=excluded.received_at, body_sha256=excluded.body_sha256, "
                    "updated_at=excluded.updated_at, prior_status=excluded.prior_status, "
                    "conflict_body='', conflict_source='', conflict_source_ref='', conflict_sha256='', "
                    "conflict_at=NULL",
                    (uid, new_status, clean_body, source, clean_ref, next_rev, stamp, new_sha, stamp, new_status),
                )
                new_ver = int(job_row["version"]) + 1
                conn.execute("UPDATE jobs SET version = ?, updated_at = ? WHERE uid = ?", (new_ver, stamp, uid))
                self._record_history(conn, uid, "jd_replaced", {"revision": next_rev, "status": new_status, "source": source})
                self._enqueue_sync(
                    conn,
                    uid=uid,
                    event_type="jd_updated",
                    job_version=new_ver,
                    summary=f"{job_row['company']} · {job_row['title']} JD 已更新为 {new_status}",
                    payload={"jd_status": new_status, "revision": next_rev},
                )
                return self._read_jd_row(conn, uid)

            # Auto / non-replace write: backfill missing/partial, otherwise enter conflict on differing ready body.
            if cur_status in ("missing", "partial") or not cur_body:
                if new_status == "missing" and cur_body:
                    return self._read_jd_row(conn, uid)
                next_rev = cur_rev + 1
                conn.execute(
                    "INSERT INTO job_jd(uid, status, body, source, source_ref, revision, received_at, "
                    "body_sha256, updated_at, prior_status) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
                    "ON CONFLICT(uid) DO UPDATE SET status=excluded.status, body=excluded.body, "
                    "source=excluded.source, source_ref=excluded.source_ref, revision=excluded.revision, "
                    "received_at=excluded.received_at, body_sha256=excluded.body_sha256, "
                    "updated_at=excluded.updated_at, prior_status=excluded.prior_status",
                    (uid, new_status, clean_body, source, clean_ref, next_rev, stamp, new_sha, stamp, new_status),
                )
                new_ver = int(job_row["version"]) + 1
                conn.execute("UPDATE jobs SET version = ?, updated_at = ? WHERE uid = ?", (new_ver, stamp, uid))
                self._record_history(conn, uid, "jd_filled", {"revision": next_rev, "status": new_status, "source": source})
                return self._read_jd_row(conn, uid)

            # Current JD is already ready (or conflict) and incoming text differs.
            if new_status == "ready":
                next_rev = cur_rev + 1
                prior = cur["prior_status"] if cur_status == "conflict" else cur_status
                conn.execute(
                    "UPDATE job_jd SET status='conflict', prior_status=?, conflict_body=?, "
                    "conflict_source=?, conflict_source_ref=?, conflict_sha256=?, conflict_at=?, "
                    "revision=?, updated_at=? WHERE uid = ?",
                    (prior, clean_body, source, clean_ref, new_sha, stamp, next_rev, stamp, uid),
                )
                self._record_history(conn, uid, "jd_conflict", {"revision": next_rev, "source": source})
                return self._read_jd_row(conn, uid)

            # Never downgrade an existing ready JD with partial/missing incoming text.
            return self._read_jd_row(conn, uid)

    # ------------------------------------------------ idempotent request helper
    def _check_request_id(
        self,
        conn: sqlite3.Connection,
        request_id: str,
        payload_sha: str,
    ) -> tuple[int, dict[str, Any]] | None:
        rid = (request_id or "").strip()
        if not rid:
            return None
        row = conn.execute("SELECT * FROM requests WHERE request_id = ?", (rid,)).fetchone()
        if row is None:
            return None
        if str(row["payload_sha"]) != payload_sha:
            raise CoreError(
                "request_conflict",
                f"重复的 request_id `{rid}` 携带了不同载荷",
                status_code=409,
            )
        return int(row["http_status"]), json.loads(str(row["response"]))

    def _save_request_result(
        self,
        conn: sqlite3.Connection,
        *,
        request_id: str,
        uid: str,
        op: str,
        payload_sha: str,
        http_status: int,
        response: dict[str, Any],
    ) -> None:
        rid = (request_id or "").strip()
        if not rid:
            return
        conn.execute(
            "INSERT OR IGNORE INTO requests(request_id, uid, op, payload_sha, http_status, response, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (rid, uid, op, payload_sha, int(http_status), json.dumps(response, ensure_ascii=False), now_iso()),
        )

    # ------------------------------------------------------- progress & actions
    def apply_progress(
        self,
        ident: str,
        *,
        op: str,
        version: int,
        request_id: str = "",
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Apply a user-confirmed progress transition with version locking & idempotency."""
        self._require_writable(f"progress:{op}")
        extra = payload or {}
        req_sig = _payload_hash({"ident": ident, "op": op, "version": version, "payload": extra})
        stamp = now_iso()

        with self._write_tx() as conn:
            cached = self._check_request_id(conn, request_id, req_sig)
            if cached is not None:
                return cached[1]

            uid = self.resolve_uid(conn, ident)
            if not uid:
                raise CoreError("invalid_request", "岗位编号格式无效")
            row = conn.execute("SELECT * FROM jobs WHERE uid = ?", (uid,)).fetchone()
            if row is None:
                raise CoreError("not_found", f"未找到岗位：{ident}", status_code=404)
            if int(row["version"]) != int(version):
                raise CoreError(
                    "version_conflict",
                    f"岗位版本冲突：当前版本 {row['version']}，收到 {version}",
                    status_code=409,
                    data={"job": self._build_job_summary(conn, row)},
                )

            updates: dict[str, Any] = {}
            sync_summary = ""
            if op == "focus":
                updates["focused"] = 1
                updates["handled"] = 1
                sync_summary = "标记为重点关注"
            elif op == "unfocus":
                updates["focused"] = 0
                sync_summary = "取消重点关注"
            elif op == "skip":
                snapshot = {
                    "focused": int(row["focused"]),
                    "closed": int(row["closed"]),
                    "skipped": int(row["skipped"]),
                    "handled": int(row["handled"]),
                }
                updates["skipped"] = 1
                updates["handled"] = 1
                updates["closed"] = 1
                updates["close_reason"] = clean_text(str(extra.get("reason") or "本人跳过"), max_len=120)
                updates["restore_snapshot"] = json.dumps(snapshot, ensure_ascii=False)
                sync_summary = f"跳过并归档（{updates['close_reason']}）"
            elif op == "restore":
                snap = json.loads(str(row["restore_snapshot"] or "{}"))
                updates["skipped"] = 0
                updates["closed"] = 0
                updates["close_reason"] = ""
                updates["focused"] = int(snap.get("focused", 0))
                updates["handled"] = int(snap.get("handled", 1))
                sync_summary = "从归档恢复活跃"
            elif op == "sent":
                updates["sent"] = 1
                updates["handled"] = 1
                rstatus = str(extra.get("resume_status") or "sent_unknown")
                if rstatus not in ("sent_unknown", "sent_known"):
                    rstatus = "sent_unknown"
                updates["resume_status"] = rstatus
                sync_summary = "本人确认已发送简历"
            elif op == "contact":
                updates["contacted"] = 1
                updates["handled"] = 1
                sync_summary = "更新为沟通中"
            elif op == "set_resume":
                rstatus = str(extra.get("resume_status") or "")
                if rstatus not in RESUME_STATUSES:
                    raise CoreError("invalid_request", f"无效简历状态：{rstatus}")
                updates["resume_status"] = rstatus
                if rstatus in ("sent_unknown", "sent_known"):
                    updates["sent"] = 1
                updates["handled"] = 1
                sync_summary = f"更新简历状态为 {rstatus}"
            elif op == "interview":
                updates["interview_active"] = 1
                updates["handled"] = 1
                if "start" in extra:
                    updates["start"] = extra["start"]
                if "mode" in extra:
                    updates["mode"] = clean_text(str(extra["mode"] or ""), max_len=60)
                if "next_step" in extra:
                    updates["next_step"] = clean_text(str(extra["next_step"] or ""), max_len=120)
                sync_summary = "进入面试中"
            elif op == "offer":
                updates["offer_active"] = 1
                updates["handled"] = 1
                sync_summary = "进入 Offer与谈薪"
            elif op == "close":
                updates["closed"] = 1
                updates["handled"] = 1
                updates["close_reason"] = clean_text(str(extra.get("reason") or "已结束"), max_len=120)
                sync_summary = f"确认已结束（{updates['close_reason']}）"
            elif op == "set_match":
                updates["match_summary"] = clean_text(str(extra.get("match") or ""), max_len=240)
                updates["risk_summary"] = clean_text(str(extra.get("risk") or ""), max_len=240)
                if "rank" in extra:
                    updates["rank"] = extra["rank"]
                sync_summary = "更新岗位匹配与风险摘要"
            else:
                raise CoreError("invalid_request", f"不支持的进度操作：{op}")

            new_ver = int(row["version"]) + 1
            updates["version"] = new_ver
            updates["updated_at"] = stamp
            set_clause = ", ".join(f"{k} = ?" for k in updates)
            conn.execute(f"UPDATE jobs SET {set_clause} WHERE uid = ?", (*updates.values(), uid))
            self._record_history(conn, uid, f"progress:{op}", {"version": new_ver, "summary": sync_summary})
            self._enqueue_sync(
                conn,
                uid=uid,
                event_type=f"progress:{op}",
                job_version=new_ver,
                summary=f"{row['company']} · {row['title']}：{sync_summary}",
                payload={"op": op, "version": new_ver},
            )
            fresh = conn.execute("SELECT * FROM jobs WHERE uid = ?", (uid,)).fetchone()
            result = {
                "version": new_ver,
                "job": self._build_job_summary(conn, fresh),
                "todos": self._list_job_todos(conn, uid),
            }
            self._save_request_result(
                conn,
                request_id=request_id,
                uid=uid,
                op=f"progress:{op}",
                payload_sha=req_sig,
                http_status=200,
                response=result,
            )
            return result

    # ------------------------------------------ todos & non-resurrection rules
    def _list_job_todos(self, conn: sqlite3.Connection, uid: str) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        # 1. Open manual & derived todos in `todos` table
        for t in conn.execute(
            "SELECT * FROM todos WHERE uid = ? AND decided = '' ORDER BY created_at ASC",
            (uid,),
        ).fetchall():
            items.append({
                "todo_id": str(t["todo_id"]),
                "id": uid,
                "origin": str(t["origin"]),
                "kind": str(t["kind"]),
                "title": str(t["title"]),
                "due": t["due"],
                "priority": str(t["priority"]),
                "target": str(t["target"]),
                "before": "",
                "proposed": "",
                "apply_state": "open",
                "choices": ["complete", "ignore"],
            })
        # 2. High-risk confirmation proposals (open / pending_apply / apply_failed)
        for p in conn.execute(
            "SELECT * FROM proposals WHERE uid = ? AND resolved_at IS NULL ORDER BY created_at ASC",
            (uid,),
        ).fetchall():
            astate = str(p["apply_state"])
            choices = (
                ["accept", "keep"]
                if astate == "open"
                else (["retry"] if astate == "apply_failed" else [])
            )
            items.append({
                "todo_id": str(p["proposal_id"]),
                "id": uid,
                "origin": "derived",
                "kind": str(p["kind"]),
                "title": str(p["title"]),
                "due": None,
                "priority": "high",
                "target": "confirm",
                "before": str(p["before_text"]),
                "proposed": str(p["proposed_text"]),
                "apply_state": astate,
                "choices": choices,
                "operation_id": str(p["operation_id"]),
            })
        return items

    def add_manual_todo(
        self,
        ident: str,
        *,
        kind: str = "decide",
        title: str = "",
        due: str | None = None,
        version: int,
        request_id: str = "",
    ) -> dict[str, Any]:
        """Add or merge an active manual todo for a job."""
        self._require_writable("add_todo")
        if kind not in MANUAL_TODO_KINDS:
            raise CoreError("invalid_request", f"无效人工待办类型：{kind}")
        default_titles = {
            "decide": "决定是否推进该岗位",
            "reply": "回复招聘方消息",
            "send_resume": "核对并在原站发送简历",
            "follow_up": "跟进岗位进展",
        }
        clean_title = clean_text(title or default_titles[kind], max_len=160).strip()
        req_sig = _payload_hash({"ident": ident, "kind": kind, "title": clean_title, "due": due, "version": version})
        stamp = now_iso()

        with self._write_tx() as conn:
            cached = self._check_request_id(conn, request_id, req_sig)
            if cached is not None:
                return cached[1]
            uid = self.resolve_uid(conn, ident)
            if not uid:
                raise CoreError("invalid_request", "岗位编号格式无效")
            row = conn.execute("SELECT * FROM jobs WHERE uid = ?", (uid,)).fetchone()
            if row is None:
                raise CoreError("not_found", f"未找到岗位：{ident}", status_code=404)
            if int(row["version"]) != int(version):
                raise CoreError("version_conflict", "岗位版本冲突", status_code=409)

            # Merge duplicate open manual todo of same kind.
            existing = conn.execute(
                "SELECT * FROM todos WHERE uid = ? AND origin = 'manual' AND kind = ? AND decided = ''",
                (uid, kind),
            ).fetchone()
            if existing is None:
                todo_id = f"m_{secrets.token_hex(6)}"
                conn.execute(
                    "INSERT INTO todos(todo_id, uid, origin, kind, title, priority, target, due, event_key, created_at) "
                    "VALUES (?, ?, 'manual', ?, ?, 'normal', 'detail', ?, '', ?)",
                    (todo_id, uid, kind, clean_title, due, stamp),
                )
            new_ver = int(row["version"]) + 1
            conn.execute("UPDATE jobs SET version = ?, handled = 1, updated_at = ? WHERE uid = ?", (new_ver, stamp, uid))
            fresh = conn.execute("SELECT * FROM jobs WHERE uid = ?", (uid,)).fetchone()
            result = {
                "version": new_ver,
                "job": self._build_job_summary(conn, fresh),
                "todos": self._list_job_todos(conn, uid),
            }
            self._save_request_result(
                conn,
                request_id=request_id,
                uid=uid,
                op="add_todo",
                payload_sha=req_sig,
                http_status=200,
                response=result,
            )
            return result

    def emit_derived_todo(
        self,
        ident: str,
        *,
        kind: str,
        event_key: str,
        title: str,
        due: str | None = None,
        priority: str = "normal",
        target: str = "detail",
    ) -> dict[str, Any]:
        """Emit a derived todo guarded by persistent event_key non-resurrection."""
        self._require_writable("emit_derived_todo")
        if kind in HIGH_RISK_KINDS:
            raise CoreError("invalid_request", "高风险变更必须通过 propose_change 生成确认提案")
        clean_key = clean_text(event_key, max_len=128).strip()
        if not clean_key:
            raise CoreError("invalid_request", "派生待办必须提供稳定 event_key")
        stamp = now_iso()

        with self._write_tx() as conn:
            uid = self.resolve_uid(conn, ident)
            if not uid or conn.execute("SELECT 1 FROM jobs WHERE uid = ?", (uid,)).fetchone() is None:
                raise CoreError("not_found", f"未找到岗位：{ident}", status_code=404)
            # Non-resurrection check: if already disposed, never re-emit.
            disposed = conn.execute(
                "SELECT decision FROM todo_dispositions WHERE event_key = ?",
                (clean_key,),
            ).fetchone()
            if disposed is not None:
                return {"created": False, "suppressed": True, "prior_decision": str(disposed["decision"])}
            existing = conn.execute(
                "SELECT todo_id FROM todos WHERE event_key = ? AND decided = ''",
                (clean_key,),
            ).fetchone()
            if existing is not None:
                return {"created": False, "suppressed": False, "todo_id": str(existing["todo_id"])}
            todo_id = f"d_{sha256_text(clean_key)[:12]}"
            conn.execute(
                "INSERT INTO todos(todo_id, uid, origin, kind, title, priority, target, due, event_key, created_at) "
                "VALUES (?, ?, 'derived', ?, ?, ?, ?, ?, ?, ?)",
                (
                    todo_id,
                    uid,
                    kind,
                    clean_text(title, max_len=160),
                    "high" if priority == "high" else "normal",
                    clean_text(target, max_len=32),
                    due,
                    clean_key,
                    stamp,
                ),
            )
            return {"created": True, "suppressed": False, "todo_id": todo_id}

    def resolve_todo(
        self,
        ident: str,
        *,
        todo_id: str,
        decision: str,
        version: int,
        request_id: str = "",
    ) -> dict[str, Any]:
        """Resolve a regular todo (`complete`/`ignore`) or high-risk proposal (`accept`/`keep`/`retry`)."""
        self._require_writable("resolve_todo")
        req_sig = _payload_hash(
            {"ident": ident, "todo_id": todo_id, "decision": decision, "version": version}
        )
        stamp = now_iso()

        with self._write_tx() as conn:
            cached = self._check_request_id(conn, request_id, req_sig)
            if cached is not None:
                return cached[1]
            uid = self.resolve_uid(conn, ident)
            if not uid:
                raise CoreError("invalid_request", "岗位编号格式无效")
            row = conn.execute("SELECT * FROM jobs WHERE uid = ?", (uid,)).fetchone()
            if row is None:
                raise CoreError("not_found", f"未找到岗位：{ident}", status_code=404)
            if int(row["version"]) != int(version):
                raise CoreError("version_conflict", "岗位版本冲突", status_code=409)

            # Check regular todo first
            todo = conn.execute(
                "SELECT * FROM todos WHERE todo_id = ? AND uid = ?",
                (todo_id, uid),
            ).fetchone()
            if todo is not None:
                if str(todo["decided"]):
                    raise CoreError("stale_todo", "该待办已处理", status_code=409)
                if decision not in ("complete", "ignore"):
                    raise CoreError("invalid_request", "普通待办仅允许 complete 或 ignore")
                conn.execute(
                    "UPDATE todos SET decided = ?, decided_at = ?, decision_request_id = ? WHERE todo_id = ?",
                    (decision, stamp, request_id, todo_id),
                )
                if str(todo["event_key"]):
                    conn.execute(
                        "INSERT OR REPLACE INTO todo_dispositions"
                        "(event_key, todo_id, uid, kind, decision, decided_at, request_id) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (str(todo["event_key"]), todo_id, uid, str(todo["kind"]), decision, stamp, request_id),
                    )
                new_ver = int(row["version"]) + 1
                conn.execute("UPDATE jobs SET version = ?, updated_at = ? WHERE uid = ?", (new_ver, stamp, uid))
                fresh = conn.execute("SELECT * FROM jobs WHERE uid = ?", (uid,)).fetchone()
                result = {
                    "version": new_ver,
                    "job": self._build_job_summary(conn, fresh),
                    "todos": self._list_job_todos(conn, uid),
                }
                self._save_request_result(
                    conn, request_id=request_id, uid=uid, op="resolve_todo",
                    payload_sha=req_sig, http_status=200, response=result,
                )
                return result

            # Otherwise check high-risk proposal
            prop = conn.execute(
                "SELECT * FROM proposals WHERE proposal_id = ? AND uid = ?",
                (todo_id, uid),
            ).fetchone()
            if prop is None:
                raise CoreError("not_found", f"未找到待办或确认项：{todo_id}", status_code=404)
            if prop["resolved_at"] is not None:
                raise CoreError("stale_todo", "该高风险确认项已完结", status_code=409)

            astate = str(prop["apply_state"])
            if decision == "keep":
                if astate != "open":
                    raise CoreError("stale_todo", "仅 open 状态允许保留原安排", status_code=409)
                conn.execute(
                    "UPDATE proposals SET resolved_at = ?, updated_at = ? WHERE proposal_id = ?",
                    (stamp, stamp, todo_id),
                )
                conn.execute(
                    "INSERT OR REPLACE INTO todo_dispositions"
                    "(event_key, todo_id, uid, kind, decision, decided_at, request_id) "
                    "VALUES (?, ?, ?, ?, 'keep', ?, ?)",
                    (str(prop["event_key"]), todo_id, uid, str(prop["kind"]), stamp, request_id),
                )
                self._record_history(conn, uid, "proposal_kept", {"proposal_id": todo_id, "kind": str(prop["kind"])})
            elif decision == "accept":
                if astate != "open":
                    raise CoreError("stale_todo", "该确认项已进入执行阶段", status_code=409)
                op_id = f"op_{secrets.token_hex(6)}"
                conn.execute(
                    "UPDATE proposals SET apply_state = 'pending_apply', operation_id = ?, updated_at = ? "
                    "WHERE proposal_id = ?",
                    (op_id, stamp, todo_id),
                )
                self._record_history(conn, uid, "proposal_accepted", {"proposal_id": todo_id, "operation_id": op_id})
                self._enqueue_sync(
                    conn,
                    uid=uid,
                    event_type="confirm_accepted",
                    job_version=int(row["version"]) + 1,
                    summary=f"{row['company']} · {row['title']} 确认变更：{prop['proposed_text']}",
                    payload={
                        "proposal_id": todo_id,
                        "operation_id": op_id,
                        "kind": str(prop["kind"]),
                        "proposed_value": json.loads(str(prop["proposed_value"] or "{}")),
                    },
                )
            elif decision == "retry":
                if astate != "apply_failed":
                    raise CoreError("stale_todo", "仅 apply_failed 状态允许重试", status_code=409)
                conn.execute(
                    "UPDATE proposals SET apply_state = 'pending_apply', updated_at = ? WHERE proposal_id = ?",
                    (stamp, todo_id),
                )
                self._record_history(conn, uid, "proposal_retried", {"proposal_id": todo_id})
            else:
                raise CoreError("invalid_request", "高风险确认项仅允许 accept、keep 或 retry")

            new_ver = int(row["version"]) + 1
            conn.execute("UPDATE jobs SET version = ?, updated_at = ? WHERE uid = ?", (new_ver, stamp, uid))
            fresh = conn.execute("SELECT * FROM jobs WHERE uid = ?", (uid,)).fetchone()
            result = {
                "version": new_ver,
                "job": self._build_job_summary(conn, fresh),
                "todos": self._list_job_todos(conn, uid),
            }
            self._save_request_result(
                conn, request_id=request_id, uid=uid, op="resolve_proposal",
                payload_sha=req_sig, http_status=200, response=result,
            )
            return result

    # ---------------------------------------------- high-risk change proposals
    def propose_change(
        self,
        ident: str,
        *,
        kind: str,
        event_key: str,
        title: str,
        before_text: str,
        proposed_text: str,
        before_value: dict[str, Any] | None = None,
        proposed_value: dict[str, Any] | None = None,
        source: str = "auto",
        source_ref: str = "",
    ) -> dict[str, Any]:
        """Register a high-risk proposal without mutating confirmed job facts."""
        self._require_writable("propose_change")
        if kind not in HIGH_RISK_KINDS:
            raise CoreError("invalid_request", f"无效高风险变更类型：{kind}")
        clean_key = clean_text(event_key, max_len=128).strip()
        if not clean_key or not before_text.strip() or not proposed_text.strip():
            raise CoreError("invalid_request", "高风险提议必须提供 event_key、原值与提议值")
        stamp = now_iso()

        with self._write_tx() as conn:
            uid = self.resolve_uid(conn, ident)
            if not uid or conn.execute("SELECT 1 FROM jobs WHERE uid = ?", (uid,)).fetchone() is None:
                raise CoreError("not_found", f"未找到岗位：{ident}", status_code=404)
            disposed = conn.execute(
                "SELECT decision FROM todo_dispositions WHERE event_key = ?",
                (clean_key,),
            ).fetchone()
            if disposed is not None:
                return {"created": False, "suppressed": True, "prior_decision": str(disposed["decision"])}
            existing = conn.execute(
                "SELECT proposal_id, apply_state FROM proposals WHERE event_key = ?",
                (clean_key,),
            ).fetchone()
            if existing is not None:
                return {
                    "created": False,
                    "suppressed": False,
                    "proposal_id": str(existing["proposal_id"]),
                    "apply_state": str(existing["apply_state"]),
                }
            proposal_id = f"p_{sha256_text(clean_key)[:12]}"
            conn.execute(
                "INSERT INTO proposals("
                "proposal_id, uid, kind, event_key, title, before_text, proposed_text, "
                "before_value, proposed_value, apply_state, source, source_ref, created_at, updated_at"
                ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'open', ?, ?, ?, ?)",
                (
                    proposal_id,
                    uid,
                    kind,
                    clean_key,
                    clean_text(title, max_len=160),
                    clean_text(before_text, max_len=240),
                    clean_text(proposed_text, max_len=240),
                    json.dumps(clean_value(before_value or {}), ensure_ascii=False),
                    json.dumps(clean_value(proposed_value or {}), ensure_ascii=False),
                    clean_text(source, max_len=60),
                    clean_text(source_ref, max_len=240),
                    stamp,
                    stamp,
                ),
            )
            return {"created": True, "suppressed": False, "proposal_id": proposal_id, "apply_state": "open"}

    def finalize_proposal(
        self,
        proposal_id: str,
        *,
        operation_id: str,
        ok: bool,
        detail: str = "",
    ) -> dict[str, Any]:
        """Complete or mark failed a pending_apply proposal after external/ledger checks."""
        self._require_writable("finalize_proposal")
        stamp = now_iso()
        with self._write_tx() as conn:
            prop = conn.execute("SELECT * FROM proposals WHERE proposal_id = ?", (proposal_id,)).fetchone()
            if prop is None:
                raise CoreError("not_found", f"未找到高风险提案：{proposal_id}", status_code=404)
            if str(prop["apply_state"]) != "pending_apply" or prop["resolved_at"] is not None:
                raise CoreError("stale_todo", "提案不在 pending_apply 状态", status_code=409)
            if str(prop["operation_id"]) != operation_id:
                raise CoreError("conflict", "操作号不匹配，拒绝过期回执", status_code=409)

            uid = str(prop["uid"])
            row = conn.execute("SELECT * FROM jobs WHERE uid = ?", (uid,)).fetchone()
            if not ok:
                conn.execute(
                    "UPDATE proposals SET apply_state = 'apply_failed', updated_at = ? WHERE proposal_id = ?",
                    (stamp, proposal_id),
                )
                self._record_history(conn, uid, "proposal_failed", {"proposal_id": proposal_id, "detail": clean_text(detail, 200)})
                return {"proposal_id": proposal_id, "apply_state": "apply_failed"}

            # Atomically apply the confirmed proposal value to the job row.
            proposed = json.loads(str(prop["proposed_value"] or "{}"))
            kind = str(prop["kind"])
            new_ver = int(row["version"]) + 1
            if kind == "change_time":
                conn.execute(
                    "UPDATE jobs SET start = ?, version = ?, updated_at = ? WHERE uid = ?",
                    (proposed.get("start"), new_ver, stamp, uid),
                )
            elif kind == "cancel_interview":
                conn.execute(
                    "UPDATE jobs SET interview_active = 0, start = NULL, version = ?, updated_at = ? WHERE uid = ?",
                    (new_ver, stamp, uid),
                )
            elif kind == "close_job":
                conn.execute(
                    "UPDATE jobs SET closed = 1, close_reason = ?, version = ?, updated_at = ? WHERE uid = ?",
                    (clean_text(str(proposed.get("reason") or "已结束"), 120), new_ver, stamp, uid),
                )
            else:
                conn.execute("UPDATE jobs SET version = ?, updated_at = ? WHERE uid = ?", (new_ver, stamp, uid))

            conn.execute(
                "UPDATE proposals SET resolved_at = ?, updated_at = ? WHERE proposal_id = ?",
                (stamp, stamp, proposal_id),
            )
            conn.execute(
                "INSERT OR REPLACE INTO todo_dispositions"
                "(event_key, todo_id, uid, kind, decision, decided_at, request_id) "
                "VALUES (?, ?, ?, ?, 'accept', ?, ?)",
                (str(prop["event_key"]), proposal_id, uid, kind, stamp, operation_id),
            )
            self._record_history(conn, uid, "proposal_applied", {"proposal_id": proposal_id, "kind": kind})
            return {"proposal_id": proposal_id, "apply_state": "applied", "version": new_ver}

    # ------------------------------------------- pure local sync queue (CLI)
    def sync_pull(self, *, limit: int = 50) -> dict[str, Any]:
        """Read unacknowledged owner-confirmed deltas with cursor pagination."""
        safe_limit = max(1, min(int(limit), 200))
        with self._read_conn() as conn:
            meta = conn.execute("SELECT acked_seq, acked_at FROM sync_meta WHERE id = 1").fetchone()
            acked = int(meta["acked_seq"])
            rows = conn.execute(
                "SELECT seq, event_id, uid, event_type, job_version, summary, payload, created_at "
                "FROM sync_queue WHERE seq > ? ORDER BY seq ASC LIMIT ?",
                (acked, safe_limit + 1),
            ).fetchall()
            has_more = len(rows) > safe_limit
            batch = rows[:safe_limit]
            events = [
                {
                    "seq": int(r["seq"]),
                    "event_id": str(r["event_id"]),
                    "job_id": str(r["uid"]),
                    "event_type": str(r["event_type"]),
                    "job_version": int(r["job_version"]),
                    "summary": str(r["summary"]),
                    "payload": json.loads(str(r["payload"] or "{}")),
                    "created_at": str(r["created_at"]),
                }
                for r in batch
            ]
            next_cursor = int(batch[-1]["seq"]) if batch else acked
            return {
                "cursor": acked,
                "next_cursor": next_cursor,
                "has_more": has_more,
                "count": len(events),
                "events": events,
                "last_acked_at": str(meta["acked_at"] or ""),
            }

    def sync_ack(self, through_cursor: int) -> dict[str, Any]:
        """Idempotently acknowledge consumption up to `through_cursor`."""
        self._require_writable("sync_ack")
        if not isinstance(through_cursor, int) or through_cursor < 0:
            raise CoreError("invalid_request", "cursor 必须为非负整数")
        stamp = now_iso()
        with self._write_tx() as conn:
            meta = conn.execute("SELECT acked_seq FROM sync_meta WHERE id = 1").fetchone()
            current_acked = int(meta["acked_seq"])
            latest = int(conn.execute("SELECT COALESCE(MAX(seq), 0) FROM sync_queue").fetchone()[0])
            if through_cursor > latest:
                raise CoreError("invalid_request", f"游标 {through_cursor} 超出当前最新序号 {latest}")
            if through_cursor <= current_acked:
                return {"acked_cursor": current_acked, "newly_acked": 0, "idempotent": True}
            newly = int(
                conn.execute(
                    "SELECT COUNT(*) FROM sync_queue WHERE seq > ? AND seq <= ?",
                    (current_acked, through_cursor),
                ).fetchone()[0]
            )
            conn.execute(
                "UPDATE sync_meta SET acked_seq = ?, acked_at = ? WHERE id = 1",
                (through_cursor, stamp),
            )
            return {"acked_cursor": through_cursor, "newly_acked": newly, "idempotent": False}
