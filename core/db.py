"""SQLite WAL connection factory, idempotent schema, and consistent backups."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sqlite3
from typing import Any

from core.config import WorkspacePaths
from core.models import CoreError, now_iso

SCHEMA_VERSION = 1

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS jobs (
    uid TEXT PRIMARY KEY,
    version INTEGER NOT NULL DEFAULT 1,
    company TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT '',
    location TEXT NOT NULL DEFAULT '',
    salary_text TEXT NOT NULL DEFAULT '',
    channel TEXT NOT NULL DEFAULT 'manual',
    source_url TEXT NOT NULL DEFAULT '',
    canonical_url TEXT NOT NULL DEFAULT '',
    platform_job_id TEXT NOT NULL DEFAULT '',
    inbound_id TEXT NOT NULL DEFAULT '',
    focused INTEGER NOT NULL DEFAULT 0,
    skipped INTEGER NOT NULL DEFAULT 0,
    handled INTEGER NOT NULL DEFAULT 0,
    closed INTEGER NOT NULL DEFAULT 0,
    close_reason TEXT NOT NULL DEFAULT '',
    contacted INTEGER NOT NULL DEFAULT 0,
    sent INTEGER NOT NULL DEFAULT 0,
    offer_active INTEGER NOT NULL DEFAULT 0,
    interview_active INTEGER NOT NULL DEFAULT 0,
    resume_status TEXT NOT NULL DEFAULT 'unknown',
    rank INTEGER,
    next_step TEXT NOT NULL DEFAULT '',
    target TEXT DEFAULT 'detail',
    start TEXT,
    mode TEXT NOT NULL DEFAULT '',
    match_summary TEXT NOT NULL DEFAULT '',
    risk_summary TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    role_track TEXT NOT NULL DEFAULT '',
    locked_fields TEXT NOT NULL DEFAULT '[]',
    restore_snapshot TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS job_alias (
    alias TEXT PRIMARY KEY,
    canonical_uid TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY (canonical_uid) REFERENCES jobs(uid) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS job_jd (
    uid TEXT PRIMARY KEY,
    status TEXT NOT NULL DEFAULT 'missing',
    body TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT '',
    source_ref TEXT NOT NULL DEFAULT '',
    revision INTEGER NOT NULL DEFAULT 0,
    received_at TEXT,
    body_sha256 TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL,
    prior_status TEXT NOT NULL DEFAULT 'missing',
    conflict_body TEXT NOT NULL DEFAULT '',
    conflict_source TEXT NOT NULL DEFAULT '',
    conflict_source_ref TEXT NOT NULL DEFAULT '',
    conflict_sha256 TEXT NOT NULL DEFAULT '',
    conflict_at TEXT,
    dismissed_sha256 TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (uid) REFERENCES jobs(uid) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS todos (
    todo_id TEXT PRIMARY KEY,
    uid TEXT NOT NULL,
    origin TEXT NOT NULL DEFAULT 'manual',
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    priority TEXT NOT NULL DEFAULT 'normal',
    target TEXT NOT NULL DEFAULT 'detail',
    due TEXT,
    event_key TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    decided TEXT NOT NULL DEFAULT '',
    decided_at TEXT,
    decision_request_id TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (uid) REFERENCES jobs(uid) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS todo_dispositions (
    event_key TEXT PRIMARY KEY,
    todo_id TEXT NOT NULL,
    uid TEXT NOT NULL,
    kind TEXT NOT NULL,
    decision TEXT NOT NULL,
    decided_at TEXT NOT NULL,
    request_id TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS proposals (
    proposal_id TEXT PRIMARY KEY,
    uid TEXT NOT NULL,
    kind TEXT NOT NULL,
    event_key TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    before_text TEXT NOT NULL,
    proposed_text TEXT NOT NULL,
    before_value TEXT NOT NULL DEFAULT '{}',
    proposed_value TEXT NOT NULL DEFAULT '{}',
    apply_state TEXT NOT NULL DEFAULT 'open',
    operation_id TEXT NOT NULL DEFAULT '',
    steps TEXT NOT NULL DEFAULT '[]',
    source TEXT NOT NULL DEFAULT '',
    source_ref TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    resolved_at TEXT,
    FOREIGN KEY (uid) REFERENCES jobs(uid) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS requests (
    request_id TEXT PRIMARY KEY,
    uid TEXT NOT NULL DEFAULT '',
    op TEXT NOT NULL,
    payload_sha TEXT NOT NULL,
    http_status INTEGER NOT NULL,
    response TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sync_queue (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id TEXT NOT NULL UNIQUE,
    uid TEXT NOT NULL,
    event_type TEXT NOT NULL,
    job_version INTEGER NOT NULL DEFAULT 1,
    summary TEXT NOT NULL,
    payload TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sync_meta (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    acked_seq INTEGER NOT NULL DEFAULT 0,
    acked_at TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS job_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    uid TEXT NOT NULL,
    action TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    FOREIGN KEY (uid) REFERENCES jobs(uid) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_jobs_canonical_url ON jobs(canonical_url);
CREATE INDEX IF NOT EXISTS idx_jobs_platform_id ON jobs(channel, platform_job_id);
CREATE INDEX IF NOT EXISTS idx_todos_uid_decided ON todos(uid, decided);
CREATE INDEX IF NOT EXISTS idx_proposals_uid_state ON proposals(uid, apply_state);
CREATE INDEX IF NOT EXISTS idx_history_uid ON job_history(uid, id);
"""


def connect(db_path: Path, *, read_only: bool = False) -> sqlite3.Connection:
    """Open a WAL-enabled SQLite connection with busy_timeout=10000ms."""
    if read_only:
        if not db_path.is_file():
            raise CoreError("storage_unavailable", f"数据库文件不存在：{db_path}", status_code=503)
        uri = f"file:{db_path.as_posix()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=10.0, isolation_level=None)
    else:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(db_path), timeout=10.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 10000")
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def initialize_database(db_path: Path) -> dict[str, Any]:
    """Create schema idempotently and enforce WAL journal mode."""
    conn = connect(db_path, read_only=False)
    try:
        journal = conn.execute("PRAGMA journal_mode = WAL").fetchone()
        conn.executescript(SCHEMA_SQL)
        conn.execute(
            "INSERT OR IGNORE INTO sync_meta(id, acked_seq, acked_at) VALUES (1, 0, '')"
        )
        conn.execute(
            "INSERT OR REPLACE INTO meta(key, value) VALUES ('schema_version', ?)",
            (str(SCHEMA_VERSION),),
        )
        integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
        return {
            "path": str(db_path),
            "journal_mode": str(journal[0]).lower() if journal else "",
            "integrity": str(integrity),
            "schema_version": SCHEMA_VERSION,
        }
    finally:
        conn.close()


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def backup_workspace(
    workspace: Path,
    out_dir: Path,
    *,
    include_secrets: bool = False,
) -> dict[str, Any]:
    """Create a consistent SQLite + workspace snapshot with SHA-256 manifest.

    Excludes `.env` secrets and transient `_cache/` directories by default.
    """
    paths = WorkspacePaths(workspace)
    if not paths.db_file.is_file():
        raise CoreError("storage_unavailable", "工作区数据库尚未初始化", status_code=503)

    target_root = out_dir.expanduser().resolve()
    if target_root.exists() and any(target_root.iterdir()):
        raise CoreError("invalid_request", f"备份目标目录非空：{target_root}")
    target_root.mkdir(parents=True, exist_ok=True)

    manifest_files: dict[str, dict[str, Any]] = {}

    # 1. Consistent SQLite online backup + integrity verification
    backup_db = target_root / "board" / "tracker.sqlite3"
    backup_db.parent.mkdir(parents=True, exist_ok=True)
    src_conn = connect(paths.db_file, read_only=True)
    try:
        src_integrity = str(src_conn.execute("PRAGMA integrity_check").fetchone()[0])
        if src_integrity != "ok":
            raise CoreError("storage_unavailable", f"源数据库完整性异常：{src_integrity}", status_code=503)
        dst_conn = connect(backup_db, read_only=False)
        try:
            src_conn.backup(dst_conn)
            dst_conn.execute("PRAGMA journal_mode = WAL")
            dst_integrity = str(dst_conn.execute("PRAGMA integrity_check").fetchone()[0])
            job_count = int(dst_conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0])
        finally:
            dst_conn.close()
    finally:
        src_conn.close()

    if dst_integrity != "ok":
        raise CoreError("storage_unavailable", f"备份库完整性异常：{dst_integrity}", status_code=503)

    db_raw = backup_db.read_bytes()
    manifest_files["board/tracker.sqlite3"] = {
        "sha256": _sha256_bytes(db_raw),
        "size": len(db_raw),
    }

    # 2. Copy human/agent plaintext files (skip DB sidecars, caches, and .env by default)
    for item in sorted(paths.root.rglob("*")):
        if not item.is_file():
            continue
        rel = item.relative_to(paths.root).as_posix()
        if rel.startswith("board/tracker.sqlite3"):
            continue
        if "/_cache/" in f"/{rel}" or rel.endswith(".tmp"):
            continue
        if rel == ".env" and not include_secrets:
            continue
        raw = item.read_bytes()
        dest = target_root / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(raw)
        manifest_files[rel] = {"sha256": _sha256_bytes(raw), "size": len(raw)}

    manifest = {
        "schema_version": "1.0",
        "created_at": now_iso(),
        "integrity": dst_integrity,
        "job_count": job_count,
        "secrets_included": include_secrets,
        "files": manifest_files,
    }
    manifest_path = target_root / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {
        "backup_dir": str(target_root),
        "integrity": dst_integrity,
        "job_count": job_count,
        "file_count": len(manifest_files),
        "manifest": str(manifest_path),
    }
