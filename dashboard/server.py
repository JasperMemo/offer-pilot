"""Loopback-only HTTP adapter for the OfferPilot engine."""
from __future__ import annotations

import hashlib
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import sqlite3
import stat
import threading
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit
import webbrowser

from core import __version__, config
from core.clipboard_protocol import build_task_packet, parse_result_packet
from core.engine import OfferPilotEngine
from core.mask import clean_value
from core.models import CoreError, normalize_alias
from core.providers import ProviderRouter

Json = dict[str, Any]
HOSTS = ("127.0.0.1", "localhost")
MAX_BODY = 1024 * 1024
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
    _check_config(patch)
    _require(patch.keys() <= {
        "profile_preset", "city_groups", "custom_role_tracks", "source_labels",
        "ai_providers", "ai_routing", "provider_mode", "timezone", "interaction_mode",
    }, "不支持的设置项")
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
    _require(cfg["profile_preset"] in cfg["presets"], "未知岗位预设")
    _require(cfg.get("provider_mode", "clipboard") in ("clipboard", "api", "mcp"), "未知接入方式")


def _validate_secrets(values: Json) -> None:
    for key, value in values.items():
        _require(config.ENV_KEY_RE.fullmatch(key), "环境变量名无效")
        _require(isinstance(value, str) and "".join(value.splitlines()) == value, "密钥应为单行文本")


def _onboard_options(cfg: Json, body: Json) -> Json:
    patch = {key: body[key] for key in ("city_groups", "provider_mode") if key in body}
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


def _visible(path: Path) -> bool:
    """Skip dotfiles, Windows hidden files, junctions and symbolic links."""
    info = path.lstat()
    flags = getattr(info, "st_file_attributes", 0)
    return not (path.name.startswith(".") or stat.S_ISLNK(info.st_mode)
                or flags & (stat.FILE_ATTRIBUTE_HIDDEN | stat.FILE_ATTRIBUTE_REPARSE_POINT))


def _resumes(workspace: Path) -> Json:
    root = workspace / "resumes"
    files = []
    if root.is_dir() and _visible(root):
        for folder, dirs, names in os.walk(root):
            base = Path(folder)
            dirs[:] = [name for name in dirs if _visible(base / name)]
            for name in names:
                path = base / name
                if _visible(path) and path.is_file() and path.resolve().is_relative_to(root):
                    files.append({"path": path.relative_to(root).as_posix(), "size": path.stat().st_size})
    return {"files": sorted(files, key=lambda item: item["path"])}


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
            "monitor_only": config.is_monitor_only(),
        }

    def _configure(self, body: Json, *, onboarding: bool) -> Json:
        if config.is_monitor_only():
            raise CoreError("monitor_only_blocked", "只读模式下不能更改工作区", status_code=403)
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
                config.init_workspace(root, preset=cfg["profile_preset"])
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
            if body is not None:
                if path == "/api/settings":
                    return self._configure(body, onboarding=False)
                if path == "/api/command":
                    return _command(engine, body)
                if path == "/api/sync/ack":
                    cursor = body.get("cursor", body.get("through_cursor"))
                    _require(type(cursor) is int)
                    return engine.sync_ack(cursor)
                if path.startswith("/api/clipboard/"):
                    return _clipboard(engine, path, body)
                raise CoreError("not_found", "接口不存在", status_code=404)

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
        if ("Transfer-Encoding" in self.headers or not length.isascii() or not length.isdecimal()
                or len(length) > 10 or not 0 < int(length) <= MAX_BODY):
            raise CoreError("invalid_length", "请求体大小无效", status_code=413)
        data = self.rfile.read(int(length))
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
        if not super().parse_request():
            return False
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
