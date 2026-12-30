"""Loopback-only HTTP adapter for the OfferPilot engine."""
from __future__ import annotations

import base64
import hashlib
import hmac
from http.client import HTTPException, HTTPSConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path, PureWindowsPath
import secrets
import socket
import sqlite3
import ssl
import stat
from tempfile import NamedTemporaryFile
import threading
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit
import webbrowser

from collectors.importers import safe_link
from collectors.normalizer import import_bytes_to_workspace
from core import __version__, config
from core.agent_setup import render_agent_bundle
from core.clipboard_protocol import build_screenshot_prompt, build_task_packet, parse_result_packet
from core.engine import OfferPilotEngine
from core.mask import clean_value
from core.models import CoreError, normalize_alias
from core.providers import ProviderRouter

Json = dict[str, Any]
HOSTS = ("127.0.0.1", "localhost")
MAX_BODY = 1024 * 1024
MAX_UPLOAD = 5 * 1024 * 1024
MAX_TEXT = 256 * 1024
TEXT_EXTENSIONS = (".md", ".txt", ".json")
SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'self'; base-uri 'none'; object-src 'none'; "
                               "frame-ancestors 'none'; form-action 'none'",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cache-Control": "no-store",
}
STATIC_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
}


def _require(valid: Any, message: str = "请求参数无效") -> None:
    if not valid:
        raise CoreError("invalid_request", message)


def _text(value: Any) -> str:
    _require(isinstance(value, str) and value.strip())
    return value.strip()


def _object(value: Any) -> Json:
    _require(isinstance(value, dict), "需要 JSON 对象")
    return value


def _require_writable() -> None:
    if config.is_monitor_only():
        raise CoreError("monitor_only_blocked", "只读模式下不能更改工作区", status_code=403)


def _check_size(size: int, limit: int) -> None:
    if size > limit:
        raise CoreError("too_large", "文件超过大小限制", status_code=413)


def _decode_upload(encoded: Any, limit: int = MAX_UPLOAD) -> bytes:
    _require(isinstance(encoded, str), "需要 Base64 文本")
    _check_size(len(encoded), 4 * ((limit + 2) // 3))
    try:
        data = base64.b64decode(encoded, validate=True)
    except ValueError as exc:
        raise CoreError("invalid_request", "Base64 编码无效") from exc
    _check_size(len(data), limit)
    return data


def _workspace(path: Path | str | None) -> Path | None:
    if path is None and not os.getenv(config.ENV_WORKSPACE, "").strip():
        return None
    return config.resolve_workspace_path(path)


def _initialized(path: Path | None) -> bool:
    if path is None:
        return False
    paths = config.WorkspacePaths(path)
    return paths.config_file.is_file() and paths.db_file.is_file()


def _check_config(value: Any) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            if key.lower().replace("-", "_") in {"api_key", "token", "password", "secret", "authorization"}:
                raise CoreError("secret_in_config", "密钥必须单独写入 .env")
            _check_config(item)
    elif isinstance(value, list):
        for item in value:
            _check_config(item)


def _update_config(cfg: Json, patch: Json) -> None:
    """Allow data settings only. Never accept executable CLI configuration."""
    patch = patch.copy()  # The caller uses the original patch to decide whether to persist.
    _check_config(patch)
    _require(patch.keys() <= {
        "profile_preset", "city_groups", "custom_role_tracks", "source_labels",
        "ai_providers", "ai_routing", "provider_mode", "timezone", "interaction_mode",
        "workflow_tier", "enabled_modules",
    }, "不支持的设置项")
    modules = _object(patch.get("enabled_modules", {}))
    _require(modules.keys() <= config.WORKFLOW_TIERS["pro"]["enabled_modules"].keys()
             and all(type(value) is bool for value in modules.values()), "模块名称或开关无效")
    for key in ("custom_role_tracks", "source_labels"):
        if key in patch:
            _require(isinstance(patch[key], list) and all(isinstance(v, str) for v in patch[key]))
    for key in ("timezone", "interaction_mode"):
        if key in patch:
            _text(patch[key])
    for group, aliases in _object(patch.get("city_groups", {})).items():
        _text(group)
        _require(isinstance(aliases, list) and all(isinstance(v, str) for v in aliases))
    for name, updates in _object(patch.pop("ai_providers", {})).items():
        item = cfg["ai_providers"].setdefault(_text(name), {"type": "openai_compatible"})
        _require(item["type"] == "openai_compatible")
        _require(_object(updates).keys() <= {"type", "base_url", "model", "api_key_env", "timeout_sec"})
        item.update(updates)
        _require(item["type"] == "openai_compatible")
        url = urlsplit(_text(item.get("base_url")))
        _require(url.scheme in ("http", "https") and url.hostname and not (
            url.username or url.password or url.query or url.fragment
        ), "请使用不含凭据的 API 地址")
        _text(item.get("model"))
        _require(type(item.get("timeout_sec", 90)) is int)
        env = item.get("api_key_env", "")
        _require(isinstance(env, str) and (not env or config.ENV_KEY_RE.fullmatch(env)))
    for role, name in _object(patch.pop("ai_routing", {})).items():
        _require(name in cfg["ai_providers"], "未知服务提供方")
        cfg["ai_routing"][role] = name
    cfg.update(patch)
    _require(isinstance(cfg.get("workflow_tier"), str) and cfg["workflow_tier"] in config.WORKFLOW_TIERS,
             "未知工作流档位")
    _require(cfg["profile_preset"] in cfg["presets"], "未知岗位预设")
    _require(cfg.get("provider_mode", "clipboard") in ("clipboard", "api", "mcp"), "未知接入方式")


def _validate_secrets(values: Json) -> None:
    for key, value in values.items():
        _require(config.ENV_KEY_RE.fullmatch(key), "环境变量名无效")
        _require(isinstance(value, str) and "".join(value.splitlines()) == value, "密钥应为单行文本")


def _onboard_options(cfg: Json, body: Json) -> Json:
    patch = {key: body[key] for key in ("city_groups", "provider_mode", "enabled_modules") if key in body}
    if "workflow_tier" in body or "tier" in body:
        patch["workflow_tier"] = body.get("workflow_tier") or body.get("tier")
    if "preset" in body:
        patch["profile_preset"] = body["preset"]
    mode = body.get("provider_mode")
    values = {}
    if mode == "api":
        providers = cfg["ai_providers"]
        candidates = {p["api_key_env"]: k for k, p in providers.items()
                      if p.get("type") == "openai_compatible" and p.get("api_key_env")}
        name = body.get("provider") or candidates.get(body.get("api_key_env")) or next(iter(candidates), "")
        _require(providers.get(name, {}).get("type") == "openai_compatible", "未知 API 提供方")
        updates = {k: body[k] for k in ("api_key_env", "base_url", "model") if k in body}
        patch["ai_providers"] = {name: updates}
        patch["ai_routing"] = dict.fromkeys(cfg["ai_routing"], name)
        if body.get("api_key"):
            env = updates.get("api_key_env", providers[name].get("api_key_env"))
            values[_text(env)] = body["api_key"]
    else:
        _require(not body.get("api_key"), "仅 API 模式允许录入密钥")
        if mode == "clipboard":
            patch["ai_routing"] = dict.fromkeys(cfg["ai_routing"], "clipboard_manual")
    _update_config(cfg, patch)
    _validate_secrets(values)
    return values


def _command(engine: OfferPilotEngine, args: Json) -> Json:
    op = args.pop("op")
    if op == "upsert_job":
        _text(args.get("company"))
        _text(args.get("title"))
        return engine.upsert_job(**args)
    if op == "finalize_proposal":
        _require(type(args.get("ok")) is bool, "需要明确的执行结果")
        return engine.finalize_proposal(**args)
    ident = _text(args.pop("job_id", None))
    if op == "save_jd":
        _require(type(args.get("revision")) is int and isinstance(args.get("body"), str))
        _require(type(args.get("replace", False)) is bool)
        args.setdefault("source", "user")
        return engine.jd_put(ident, **args)
    if op == "propose_change":
        for key in ("before_value", "proposed_value"):
            if key in args:
                _object(args[key])
        return engine.propose_change(ident, **args)
    _require(type(args.get("version")) is int, "缺少有效的岗位版本")
    if op == "progress":
        action = _text(args.pop("action", None))
        _object(args.get("payload", {}))
        return engine.apply_progress(ident, op=action, **args)
    if op == "add_todo":
        return engine.add_manual_todo(ident, **args)
    if op == "resolve":
        return engine.resolve_todo(ident, **args)
    raise CoreError("invalid_request", "未知操作")


def _clipboard(engine: OfferPilotEngine, path: str, body: Json) -> Json:
    if path == "/api/clipboard/export":
        detail = engine.get_job_detail(_text(body.get("job_id")))
        if detail["jd"]["status"] != "ready":
            raise CoreError("jd_not_ready", "请先核对完整 JD", status_code=409)
        return build_task_packet(
            job=detail["job"], jd_body=detail["jd"]["body"],
            schema=body.get("schema", "job_match_v1"), profile_summary=body.get("profile_summary", ""),
        )
    if path == "/api/clipboard/parse":
        return parse_result_packet(body["raw_text"], expected_job_id=_text(body.get("expected_job_id")))
    if path == "/api/clipboard/apply":
        _require(body.get("confirmed") is True, "请先确认预览结果")
        _require(type(body.get("version")) is int, "需要岗位版本")
        expected = body.get("expected_job_id") or body.get("job_id")
        if "raw_text" in body:
            data = parse_result_packet(body["raw_text"], expected_job_id=_text(expected))["data"]
        else:
            data = _object(body.get("data"))
            _require(data.get("schema") == "job_match_v1")
            data = parse_result_packet(json.dumps(data), expected_job_id=expected)["data"]
        _require(data["schema"] == "job_match_v1", "只允许应用岗位匹配结果")
        return engine.apply_progress(
            data["job_id"], op="set_match", version=body["version"], request_id=_text(body.get("request_id")),
            payload={"match": _text(data["match"]), "risk": _text(data["risk"])},
        )
    raise CoreError("not_found", "接口不存在", status_code=404)


def _import_batch(engine: OfferPilotEngine, body: Json, *, dry_run: bool) -> Json:
    if not dry_run:
        _require_writable()
    fmt = body.get("fmt")
    _require(fmt is None or isinstance(fmt, str))
    shortlist = body.get("write_shortlist", True)
    _require(type(shortlist) is bool)
    return import_bytes_to_workspace(
        engine.workspace, filename=_text(body.get("filename")), data=_decode_upload(body.get("content_base64")),
        fmt=fmt, dry_run=dry_run, write_shortlist=shortlist,
    )


def _screenshot_preview(raw_text: str) -> Json:
    parsed = parse_result_packet(raw_text)
    _require(parsed["schema"] == "job_import_v1", "需要岗位转录回执 job_import_v1")
    data = parsed["data"]
    _require(all(isinstance(value, str) for value in data.values()), "转录字段必须为文本")
    _text(data["company"])
    _text(data["title"])
    if data.get("source_url"):
        data["source_url"] = safe_link(data["source_url"])
    return parsed


def _apply_screenshot(engine: OfferPilotEngine, body: Json) -> Json:
    _require_writable()
    _require(body.get("confirmed") is True, "请先确认预览结果")
    raw = json.dumps(_object(body.get("data")), ensure_ascii=False)
    data = _screenshot_preview(raw)["data"]
    result = engine.upsert_job(
        company=data["company"], title=data["title"], source_url=data.get("source_url", ""),
        channel=data.get("channel") or "manual", location=data.get("location", ""),
        salary_text=data.get("salary_text", ""), role_track=data.get("role_track", ""),
        notes=data.get("notes", ""),
    )
    uid = result["job"]["id"]
    if data.get("jd_body"):
        engine.jd_put(uid, body=data["jd_body"], revision=engine.jd_get(uid)["revision"],
                      source="user_image", source_ref="screenshot_import")
    if data.get("risk"):
        job = engine.get_job_detail(uid)["job"]
        engine.apply_progress(uid, op="set_match", version=job["version"],
                              payload={"match": job["match"], "risk": data["risk"]})
    detail = engine.get_job_detail(uid)
    return {"created": result["created"], "job": detail["job"], "jd": detail["jd"]}


def _recognize_screenshot(engine: OfferPilotEngine, body: Json) -> Json:
    mime = body.get("mime_type", "image/png")
    _require(mime in ("image/png", "image/jpeg", "image/webp"), "仅支持 PNG、JPEG 和 WebP")
    image = body.get("image_base64")
    _require(_decode_upload(image, 4 * 1024 * 1024), "截图内容为空")
    cfg = engine.config
    name = body.get("provider_name") or cfg["ai_routing"]["default"]
    provider = cfg["ai_providers"].get(_text(name))
    _require(provider, "未知服务提供方")
    key = (config.resolve_secret(engine.workspace, provider.get("api_key_env", ""))
           if provider.get("type") == "openai_compatible" else "")
    if not key:
        raise CoreError("missing_api_key", "当前未配置视觉 API 密钥，请改用免费剪贴板转录模式或前往设置录入 API Key",
                        status_code=400)
    url = urlsplit(_text(provider.get("base_url")))
    _require(url.scheme == "https" and url.hostname and url.username is None and not url.query
             and not url.fragment, "截图识别需要不含凭据的 HTTPS API 地址")
    content = [
        {"type": "text", "text": build_screenshot_prompt()["prompt"]},
        {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{image}"}},
    ]
    payload = {"model": _text(provider.get("model")), "messages": [{"role": "user", "content": content}]}
    timeout = max(5, min(int(provider.get("timeout_sec") or 90), 300))
    # Never follow redirects with credentials or screenshot contents.
    conn = HTTPSConnection(url.hostname, url.port, timeout=timeout, context=ssl.create_default_context())
    try:
        conn.request("POST", url.path.rstrip("/") + "/chat/completions",
                     body=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                     headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
        response = conn.getresponse()
        if response.status != 200:
            raise CoreError("provider_http_error", f"视觉 API 返回 HTTP {response.status}", status_code=502)
        raw = response.read(MAX_BODY + 1)
    except (OSError, HTTPException) as exc:
        raise CoreError("provider_network_error", "无法连接视觉 API", status_code=502) from exc
    finally:
        conn.close()
    try:
        text = json.loads(raw)["choices"][0]["message"]["content"]
        if len(raw) > MAX_BODY or not isinstance(text, str):
            raise ValueError
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise CoreError("provider_bad_response", "视觉 API 返回格式异常", status_code=502) from exc
    return _screenshot_preview(text)


def _visible(path: Path) -> bool:
    """Skip dotfiles, Windows hidden files, junctions and symbolic links."""
    if path.name.startswith("."):
        return False
    info = path.lstat()
    flags = getattr(info, "st_file_attributes", 0)
    return not (stat.S_ISLNK(info.st_mode)
                or flags & (stat.FILE_ATTRIBUTE_HIDDEN | stat.FILE_ATTRIBUTE_REPARSE_POINT))


def _safe_name(name: str) -> bool:
    # Apply Windows rules on all platforms, including drives, device names and streams.
    if not name or ".." in name or name.startswith(".") or name.endswith((" ", ".")):
        return False
    if any(ord(c) < 32 or c in '<>:"/\\|?*' for c in name):
        return False
    if hasattr(os.path, "isreserved"):
        return not os.path.isreserved(name)
    return not PureWindowsPath(name).is_reserved()


def _checked_file(root: Path, relative: str, *, allow_new: bool = False) -> Path:
    """Check every component before descending, even for links to files inside root."""
    denied = CoreError("invalid_path", "无权访问此文件", status_code=403)
    parts = relative.split("/")
    if not all(_safe_name(part) for part in parts):
        raise denied
    path = root
    try:
        if not _visible(root) or not root.is_dir() or root.resolve() != root:
            raise denied
        for part in parts:
            path = path / part
            if not _visible(path):
                raise denied
            resolved = path.resolve()
            if resolved != path or not resolved.is_relative_to(root):
                raise denied
        if not stat.S_ISREG(path.lstat().st_mode):
            raise denied
    except (FileNotFoundError, NotADirectoryError) as exc:
        if allow_new and path == root / relative and isinstance(exc, FileNotFoundError):
            return path
        raise CoreError("not_found", "文件不存在", status_code=404) from exc
    except (OSError, RuntimeError) as exc:
        raise denied from exc
    return path


def _resumes(workspace: Path) -> Json:
    root = workspace / "resumes"
    files = []
    if root.exists() and _visible(root) and root.is_dir() and root.resolve() == root:
        for folder, dirs, names in os.walk(root):
            base = Path(folder)
            dirs[:] = [name for name in dirs if _visible(base / name)
                       and (base / name).resolve().is_relative_to(root)]
            for name in names:
                path = base / name
                if _visible(path) and path.resolve().is_relative_to(root) and path.is_file():
                    files.append({"path": path.relative_to(root).as_posix(), "size": path.stat().st_size})
    return {"files": sorted(files, key=lambda item: item["path"])}


def _profile(workspace: Path) -> Json:
    file = config.WorkspacePaths(workspace).profile_file
    profile = {"status": "missing", "candidate_alias": "", "summary": "", "fact_count": 0,
               "verified_count": 0, "path": str(file)}
    try:
        path = _checked_file(file.parent, file.name)
        data = _object(json.loads(path.read_text(encoding="utf-8-sig")))
    except (CoreError, OSError, ValueError, RecursionError):
        return profile
    for key, field in (("status", "profile_status"), ("candidate_alias", "candidate_alias"), ("summary", "summary")):
        if isinstance(data.get(field), str):
            profile[key] = data[field]
    if isinstance(data.get("facts"), list):
        facts = [fact for fact in data["facts"] if isinstance(fact, dict)]
        profile["fact_count"] = len(facts)
        profile["verified_count"] = sum(fact.get("evidence_level") in ("E1", "E2")
                                        and fact.get("status") == "confirmed" for fact in facts)
    return profile


def _materials(workspace: Path) -> Json:
    files = _resumes(workspace)["files"]
    result = {"profile": _profile(workspace), "resumes_dir": str(workspace / "resumes"),
              "master_resumes": [], "tailored_resumes": [], "drafts": [], "all_files": files}
    for item in files:
        file = Path(item["path"])
        name, ext = file.name.lower(), file.suffix.lower()
        if any(word in name for word in ("master", "母版", "通用")):
            category, label = "master_resumes", "通用简历"
        elif any(word in name for word in ("greeting", "打招呼", "话术", "template")):
            category, label = "drafts", "沟通草稿"
        else:
            category, label = "tailored_resumes", "定制简历"
        item.update(name=file.name, ext=ext, previewable=ext in TEXT_EXTENSIONS,
                    category=category, status_label=label)
        result[category].append(item)
    return result


def _preview_material(workspace: Path, query: str) -> Json:
    paths = parse_qs(query, keep_blank_values=True, max_num_fields=8, errors="strict").get("path", [])
    _require(len(paths) == 1, "请指定一个文件")
    path = _checked_file(workspace / "resumes", paths[0])
    ext = path.suffix.lower()
    size = path.stat().st_size
    result = {"path": paths[0], "size": size, "ext": ext, "previewable": ext in TEXT_EXTENSIONS}
    if ext == ".pdf":
        return {**result, "binary": True, "content": ""}
    if not result["previewable"]:
        raise CoreError("invalid_path", "不支持预览此文件类型", status_code=403)
    _check_size(size, MAX_TEXT)
    with path.open("rb") as source:
        data = source.read(MAX_TEXT + 1)
    _check_size(len(data), MAX_TEXT)
    return {**result, "content": data.decode("utf-8-sig")}


def _save_material(workspace: Path, body: Json) -> Json:
    _require_writable()
    name = body.get("filename")
    _require(isinstance(name, str) and 1 <= len(name) <= 120 and _safe_name(name),
             "材料文件名无效")
    ext = Path(name).suffix.lower()
    _require(ext in (".md", ".txt", ".pdf"), "仅支持 Markdown、TXT 和 PDF")
    _require(("content" in body) != ("content_base64" in body), "请提供一种文件内容")
    if "content" in body:
        _require(ext != ".pdf" and isinstance(body["content"], str), "PDF 请使用 Base64 上传")
        data = body["content"].encode("utf-8")
        _check_size(len(data), MAX_TEXT)
    else:
        data = _decode_upload(body["content_base64"])
        if ext == ".pdf":
            _require(data.startswith(b"%PDF-"), "PDF 文件头无效")
        else:
            data.decode("utf-8")
    root = workspace / "resumes"
    try:
        root.mkdir()
    except FileExistsError:
        pass  # Validate existing roots, including broken links, before staging.
    dest = _checked_file(root, name, allow_new=True)
    staged = NamedTemporaryFile(dir=root, prefix=".upload-", delete=False)
    tmp = Path(staged.name)
    try:
        with staged:
            staged.write(data)
        _checked_file(root, name, allow_new=True)
        tmp.replace(dest)
    finally:
        tmp.unlink(missing_ok=True)
    saved = {"path": name, "name": name, "size": len(data), "ext": ext}
    return {"saved": saved, "materials": _materials(workspace)}


def _provider_status(workspace: Path | None, cfg: Json) -> list[Json]:
    if workspace:
        providers = ProviderRouter(workspace, cfg).list_provider_status()
    else:
        # No workspace selected yet. Offer the defaults without reading any .env.
        providers = [
            {"name": name, "type": item["type"], "model": item.get("model", item.get("preset", "")),
             "ready": item["type"] == "clipboard_handoff" or (
                 item["type"] == "openai_compatible" and not item.get("api_key_env")
             )}
            for name, item in cfg["ai_providers"].items()
        ]
    for status in providers:
        item = cfg["ai_providers"][status["name"]]
        env = item.get("api_key_env", "")
        key = config.resolve_secret(workspace, env) if workspace and env else ""
        status.update(api_key_env=env, base_url=item.get("base_url", ""), api_key_masked=config.mask_secret(key))
    return providers


class OfferPilotDashboardServer(ThreadingHTTPServer):
    """One local board per server. Keep the engine alive across read requests."""

    # Remember only verifiers from the last closed server, never its credentials.
    _previous: dict[tuple[str, str], bytes] = {}

    def __init__(
        self, workspace: Path | None, *, host: str = "127.0.0.1", port: int = 19626,
        static_dir: Path | None = None,
    ) -> None:
        if host not in HOSTS:
            raise ValueError("只允许回环地址 127.0.0.1 或 localhost")
        self.token = secrets.token_hex(32)
        self.instance = secrets.token_hex(16)
        self.static_dir = (static_dir or Path(__file__).with_name("static")).resolve()
        self.workspace = _workspace(workspace)
        self.engine = OfferPilotEngine(self.workspace) if _initialized(self.workspace) else None
        self._lock = threading.Lock()
        super().__init__(("127.0.0.1", port), _DashboardHandler)
        self.hosts = tuple(f"{name}:{self.server_port}" for name in HOSTS)

    def browser_key(self, host: str) -> str:
        message = f"browser:{self.instance}:{host}".encode("ascii")
        return hmac.new(self.token.encode("ascii"), message, "sha256").hexdigest()

    def server_close(self) -> None:
        if hasattr(self, "hosts"):
            type(self)._previous = {
                (host, self.instance): hashlib.sha256(self.browser_key(host).encode()).digest()
                for host in self.hosts
            }
        super().server_close()

    def health(self) -> Json:
        return {
            "app": "OfferPilot", "ok": True, "version": __version__, "port": self.server_port,
            "instance": self.instance, "initialized": self.engine is not None,
            "workspace_configured": self.workspace is not None,
        }

    def meta(self) -> Json:
        cfg = self.engine.config if self.engine else (
            config.load_config(self.workspace) if self.workspace else config.DEFAULT_CONFIG
        )
        return {
            **self.health(), "profile_preset": cfg["profile_preset"], "presets": cfg["presets"],
            "city_groups": cfg["city_groups"], "role_tracks": config.active_role_tracks(cfg),
            "source_labels": cfg["source_labels"], "providers": _provider_status(self.workspace, cfg),
            "provider_mode": cfg.get("provider_mode", "clipboard"), "ai_routing": cfg["ai_routing"],
            "workspace": str(self.workspace) if self.workspace else "",
            "workflow_tier": cfg.get("workflow_tier", "standard"),
            "workflow_tiers": config.WORKFLOW_TIERS,
            "enabled_modules": config.resolve_enabled_modules(cfg),
            "agent_bundle": render_agent_bundle(self.workspace) if self.workspace else None,
            "monitor_only": config.is_monitor_only(),
        }

    def _configure(self, body: Json, *, onboarding: bool) -> Json:
        _require_writable()
        root = self.workspace
        if onboarding and body.get("workspace"):
            root = _workspace(_text(body["workspace"]))
        if not root:
            raise CoreError("workspace_required", "请指定工作区目录")
        if onboarding:
            action = body.get("action", "init")
            _require(action in ("init", "switch"), "未知工作区操作")
            if action == "switch":
                _require(_initialized(root), "目标工作区尚未初始化")
                self.engine = OfferPilotEngine(root)
                self.workspace = root
                return self.meta()
            cfg = config.load_config(root)
            values = _onboard_options(cfg, body)
            if not _initialized(root):
                config.init_workspace(root, preset=cfg["profile_preset"], tier=cfg["workflow_tier"])
        else:
            cfg = config.load_config(root)
            _require(body.keys() <= {"config", "secrets"} and body, "请分别提交 config 和 secrets")
            _update_config(cfg, _object(body.get("config", {})))
            values = _object(body.get("secrets", {}))
            _validate_secrets(values)
        if onboarding or body.get("config"):
            config.save_config(root, cfg)
        for name, value in values.items():
            config.set_secret(root, name, value)
        self.engine = OfferPilotEngine(root)
        self.workspace = root
        return self.meta()

    def api(self, path: str, query: str, body: Json | None) -> Json:
        # Serialize workspace switches and mutations. Reads use a stable engine
        # snapshot and independent read-only SQLite connections.
        with self._lock:
            if body is None and path == "/api/meta":
                return self.meta()
            if body is not None and path == "/api/onboarding":
                return self._configure(body, onboarding=True)
            engine = self.engine
            if engine is None:
                raise CoreError("workspace_uninitialized", "请先初始化工作区", status_code=409)
            if body is not None and path != "/api/import/screenshot-recognize":
                if path == "/api/settings":
                    return self._configure(body, onboarding=False)
                if path in ("/api/import/preview", "/api/import/commit"):
                    return _import_batch(engine, body, dry_run=path == "/api/import/preview")
                if path == "/api/import/screenshot-prompt":
                    return build_screenshot_prompt(source_hint=body.get("source_hint", ""),
                                                   extra_note=body.get("extra_note", ""))
                if path == "/api/import/screenshot-parse":
                    return _screenshot_preview(body["raw_text"])
                if path == "/api/import/screenshot-apply":
                    return _apply_screenshot(engine, body)
                if path == "/api/materials/save":
                    return _save_material(engine.workspace, body)
                if path == "/api/command":
                    return _command(engine, body)
                if path == "/api/sync/ack":
                    cursor = body.get("cursor", body.get("through_cursor"))
                    _require(type(cursor) is int)
                    return engine.sync_ack(cursor)
                if path.startswith("/api/clipboard/"):
                    return _clipboard(engine, path, body)
                raise CoreError("not_found", "接口不存在", status_code=404)

        if body is not None:
            # Remote vision requests must not hold the workspace lock.
            return _recognize_screenshot(engine, body)
        if path == "/api/board":
            result = engine.list_board()
            active = [job for job in result["jobs"] if job["state"] != "已结束"]
            result["summary"] = {
                "active": len(active), "focused": sum(job["focused"] for job in active),
                "interviews": sum(job["state"] == "面试中" for job in active),
                "todos": len(result["todos"]),
            }
            return result
        if path.startswith("/api/board/"):
            ident = normalize_alias(path.removeprefix("/api/board/"))
            _require(ident, "岗位编号无效")
            return engine.get_job_detail(ident)
        if path == "/api/resumes":
            return _resumes(engine.workspace)
        if path == "/api/materials":
            return _materials(engine.workspace)
        if path == "/api/materials/preview":
            return _preview_material(engine.workspace, query)
        if path == "/api/sync/pull":
            params = parse_qs(query, max_num_fields=8)
            return engine.sync_pull(limit=int(params.get("limit", ["50"])[0]))
        raise CoreError("not_found", "接口不存在", status_code=404)


class _DashboardHandler(BaseHTTPRequestHandler):
    server: OfferPilotDashboardServer
    timeout = 15

    def log_message(self, format: str, *args: Any) -> None:
        # Request URLs and arbitrary client-supplied fields stay out of logs.
        pass

    def end_headers(self) -> None:
        for key, value in SECURITY_HEADERS.items():
            self.send_header(key, value)
        super().end_headers()

    def _send(self, status: int, content_type: str, data: bytes, headers: Json | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _json(self, result: Json, status: int = 200, headers: Json | None = None) -> None:
        data = json.dumps(clean_value(result), ensure_ascii=False, allow_nan=False).encode("utf-8")
        self._send(status, "application/json; charset=utf-8", data, headers)

    def send_error(self, code: int, message: str | None = None, explain: str | None = None) -> None:
        self.close_connection = True
        self._json(CoreError("http_error", "HTTP 请求无效").to_dict(), code)

    def _unique(self, name: str) -> str:
        values = self.headers.get_all(name, [])
        return values[0] if len(values) == 1 else ""

    def _authorize(self, host: str) -> bool:
        key = self._unique("X-Board-Token").encode("latin-1")
        if hmac.compare_digest(key, self.server.token.encode()) or hmac.compare_digest(
            key, self.server.browser_key(host).encode()
        ):
            return True

        headers = {}
        previous = self.server._previous.get((host, self._unique("X-Board-Instance")))
        if (previous and hmac.compare_digest(previous, hashlib.sha256(key).digest())
                and ("Sec-Fetch-Site" in self.headers or "Origin" in self.headers)
                and ("Sec-Fetch-Site" not in self.headers or self._unique("Sec-Fetch-Site") == "same-origin")
                and ("Origin" not in self.headers or self._unique("Origin") == f"http://{host}")):
            headers = {"X-Board-Refresh": "reload", "X-Board-Instance": self.server.instance}
        self._json(CoreError("unauthorized", "请重新加载看板").to_dict(), 401, headers)
        return False

    def _body(self, host: str) -> Json:
        if self._unique("Origin") != f"http://{host}":
            raise CoreError("invalid_origin", "请求来源无效", status_code=403)
        if self._unique("Content-Type").split(";", 1)[0].strip().lower() != "application/json":
            raise CoreError("invalid_content_type", "需要 application/json", status_code=415)
        length = self._unique("Content-Length")
        upload = self.route.startswith("/api/import/") or self.route == "/api/materials/save"
        max_body = 8 * MAX_BODY if upload else MAX_BODY
        if ("Transfer-Encoding" in self.headers or not length.isascii() or not length.isdecimal()
                or len(length) > 10 or not 0 < int(length) <= max_body):
            raise CoreError("invalid_length", "请求体大小无效", status_code=413)
        data = self.rfile.read(int(length))
        self._body_consumed = True
        _require(len(data) == int(length))
        return _object(json.loads(data.decode("utf-8")))

    def _static(self, path: str, host: str) -> None:
        name = "index.html" if path == "/" else path[1:]
        if any(part in ("", ".", "..") for part in name.split("/")) or ":" in name or "\\" in name:
            raise CoreError("invalid_path", "静态路径无效", status_code=403)
        root = self.server.static_dir
        file = (root / name).resolve()
        if not file.is_relative_to(root):
            raise CoreError("invalid_path", "静态路径无效", status_code=403)
        content_type = STATIC_TYPES.get(file.suffix.lower())
        if not content_type or not file.is_file():
            raise CoreError("not_found", "资源不存在", status_code=404)
        if file == root / "index.html":
            if "Sec-Fetch-Dest" in self.headers and self._unique("Sec-Fetch-Dest") != "document":
                raise CoreError("invalid_destination", "请直接打开看板首页", status_code=403)
            data = file.read_text(encoding="utf-8").replace(
                "__BOARD_BROWSER_KEY__", self.server.browser_key(host)
            ).replace("__BOARD_INSTANCE__", self.server.instance).encode("utf-8")
        else:
            data = file.read_bytes()
        self._send(200, content_type, data)

    def parse_request(self) -> bool:
        # Guard all methods, including those rejected by BaseHTTPRequestHandler.
        self._body_consumed = True
        if not super().parse_request():
            return False
        self._body_consumed = self.command != "POST"
        try:
            host = self._unique("Host")
            if host not in self.server.hosts:
                raise CoreError("invalid_host", "请求主机无效", status_code=421)
            url = urlsplit(self.path)
            _require(not url.scheme and not url.netloc and url.path.startswith("/"))
            self.route = unquote(url.path, errors="strict")
            self.query = url.query
            _require("\x00" not in self.route)
            return not self.route.startswith("/api/") or self._authorize(host)
        except CoreError as exc:
            self._json(exc.to_dict(), exc.status_code)
        except ValueError:
            self.send_error(400)
        return False

    def _handle(self) -> None:
        try:
            host = self._unique("Host")
            path = self.route
            body = self._body(host) if self.command == "POST" else None
            if path.startswith("/api/"):
                self._json(self.server.api(path, self.query, body))
            elif body is not None:
                raise CoreError("not_found", "接口不存在", status_code=404)
            elif path == "/health":
                self._json(self.server.health())
            elif path == "/favicon.ico":
                self._send(204, "image/x-icon", b"")
            elif path == "/favicon.svg" and not (self.server.static_dir / "favicon.svg").is_file():
                self._send(204, "image/svg+xml", b"")
            else:
                self._static(path, host)
        except CoreError as exc:
            if exc.code in ("storage_unavailable", "invalid_config"):
                exc = CoreError(exc.code, "无法读取工作区配置或数据", status_code=exc.status_code)
            self._json(exc.to_dict(), exc.status_code)
        except (KeyError, TypeError, ValueError, AttributeError, OverflowError, RecursionError):
            self._json(CoreError("invalid_request", "请求内容或参数格式无效").to_dict(), 400)
        except (ConnectionError, TimeoutError):
            self.close_connection = True
        except (OSError, sqlite3.Error, RuntimeError):
            self._json(CoreError("storage_unavailable", "工作区或资源不可用").to_dict(), 503)

    def finish(self) -> None:
        # Flush the response and gracefully half-close/drain short unread bodies so
        # Windows does not emit TCP RST (WinError 10053) when rejecting POST guards.
        if not getattr(self, "_body_consumed", True):
            try:
                if not self.wfile.closed:
                    self.wfile.flush()
                self.connection.shutdown(socket.SHUT_WR)
                self.connection.settimeout(0.05)
                drained = 0
                while drained < 65536:
                    chunk = self.connection.recv(4096)
                    if not chunk:
                        break
                    drained += len(chunk)
            except OSError:
                pass
        super().finish()

    do_GET = do_HEAD = do_POST = _handle


def create_server(
    workspace: Path | None = None, *, port: int | None = None, static_dir: Path | None = None,
) -> OfferPilotDashboardServer:
    root = _workspace(workspace)
    if port is None:
        cfg = config.load_config(root) if root else config.DEFAULT_CONFIG
        port = int(cfg["server"]["port"])
    return OfferPilotDashboardServer(root, port=port, static_dir=static_dir)


def run_server(
    workspace: Path | None = None, *, port: int | None = None, static_dir: Path | None = None,
    open_browser: bool = True,
) -> int:
    with create_server(workspace, port=port, static_dir=static_dir) as server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print(f"OfferPilot · {url}", flush=True)
        if open_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0
