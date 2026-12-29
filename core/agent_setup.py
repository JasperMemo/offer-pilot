"""Prepare local Agent instructions and opt-in, backed-up MCP configuration."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shlex
import sys
import tempfile
import tomllib
from typing import Any

from core.config import resolve_workspace_path
from core.models import CoreError

_DEFAULT_PATHS = {
    "codex": ".codex/config.toml",
    "claude": ".claude.json",
    "cursor": ".cursor/mcp.json",
    "opencode": ".config/opencode/opencode.json",
}
SUPPORTED_TARGETS = tuple(_DEFAULT_PATHS)
_SERVER = "offer-pilot"


def _quote_path(path: Path) -> str:
    if os.name == "nt":  # PowerShell single-quoted literal
        return "'" + str(path).replace("'", "''") + "'"
    return shlex.quote(str(path))


def render_agent_bundle(workspace: Path, *, repo_root: Path | None = None) -> dict[str, Any]:
    """Return copyable text for this installation without reading any client configuration."""
    ws = resolve_workspace_path(workspace)
    repo = (repo_root or Path(__file__).parents[1]).expanduser().resolve()
    skills = repo / "skills"
    boundaries = {
        "green": [
            "手动下载公开职位表，导入本地文件或粘贴获准使用的岗位文本与截图。",
            "本地去重、筛选与起草材料，核实事实并由本人确认入库。",
        ],
        "red": [
            "禁止自动抓取政府官网、政务门户或其他受限站点。",
            "禁止绕过登录墙、验证码或反爬限制。",
            "禁止自动投递、自动向招聘方发消息或编造简历事实。",
        ],
    }
    prompt = (
        "请帮我挂载 OfferPilot 求职管家（Pilot Steward）。\n"
        f"仓库位于 {repo}，外部工作区位于 {ws}。请勿改动仓库或覆盖已有资料。\n"
        f"如工作区尚未初始化，请在仓库中运行 python -B -m core init --workspace {_quote_path(ws)}。\n"
        f"挂载 {skills / 'pilot-steward' / 'SOUL.md'} 与 {skills / 'pilot-steward' / 'AGENTS.md'}，"
        f"读取 {ws / 'control' / 'MEMORY.md'}，根据工作区档位和模块设置按需加载 "
        f"{skills / 'job-*' / 'SKILL.md'}。\n"
        "为当前客户端预览 offer-pilot 的 stdio MCP 配置，经我确认后再备份并安装，随后报告连接结果。\n"
        + "\n".join(boundaries["red"])
    )
    # JSON clients don't all support cwd. Use -P to import from the specified
    # repository via PYTHONPATH even when launched in an unrelated project.
    args = ["-B", "-X", "utf8", "-m", "core", "mcp", "--workspace", str(ws)]
    env = {"PYTHONPATH": str(repo), "OFFER_PILOT_MCP_LAZY": "1"}
    stdio = {"command": sys.executable, "args": ["-P", *args], "env": env}
    opencode = {
        "type": "local",
        "command": [stdio["command"], *stdio["args"]],
        "environment": env,
        "enabled": True,
    }
    codex = {"command": sys.executable, "args": args, "cwd": str(repo)}
    toml = '[mcp_servers."offer-pilot"]\n' + "".join(
        f"{key} = {json.dumps(value, ensure_ascii=False)}\n" for key, value in codex.items()
    )
    return {
        "steward_install_prompt": prompt,
        "mcp_json_snippet": json.dumps({"mcpServers": {_SERVER: stdio}}, ensure_ascii=False, indent=2),
        "opencode_snippet": json.dumps({"mcp": {_SERVER: opencode}}, ensure_ascii=False, indent=2),
        "codex_toml_snippet": toml,
        "cli_commands": {
            target: f"offer-pilot setup-agent --target {target} --workspace {_quote_path(ws)} --apply"
            for target in SUPPORTED_TARGETS
        },
        "compliance_boundaries": boundaries,
    }


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise CoreError("invalid_config", "配置含有重复的 JSON 键，无法安全合并")
    return obj


def _merge_json(original: str, snippet: str) -> str:
    cfg = json.loads(original, object_pairs_hook=_unique_object) if original.strip() else {}
    key, servers = next(iter(json.loads(snippet).items()))
    if not isinstance(cfg, dict) or not isinstance(cfg.setdefault(key, {}), dict):
        raise CoreError("invalid_config", f"配置顶层与 {key} 必须为 JSON 对象")
    cfg[key].update(servers)
    return json.dumps(cfg, ensure_ascii=False, indent=2, allow_nan=False) + "\n"


_CODEX_HEADER = re.compile(
    r"""(?m)^[ \t]*\[\s*["']?mcp_servers["']?\s*\.\s*["']?offer-pilot["']?\s*\][ \t]*(?:#.*)?$"""
)


def _merge_toml(original: str, snippet: str) -> str:
    """Edit only the launch settings and verify the entire parsed result."""
    expected = tomllib.loads(original)
    servers = expected.setdefault("mcp_servers", {})
    if not isinstance(servers, dict) or not isinstance(servers.setdefault(_SERVER, {}), dict):
        raise CoreError("invalid_config", "mcp_servers 和 offer-pilot 必须是 TOML 表")
    settings = tomllib.loads(snippet)["mcp_servers"][_SERVER]
    servers[_SERVER].update(settings)
    header = _CODEX_HEADER.search(original)
    if header is None:
        merged = original + ("\n\n" if original else "") + snippet
    else:
        # Consume complete assignments so multiline args cannot swallow a later table.
        start = header.end() + 1
        lines = iter(original[start:].splitlines(keepends=True))
        keep = []
        for line in lines:
            if line.lstrip().startswith("["):
                keep.extend([line, *lines])
                break
            statement = line
            while True:
                try:
                    fields = tomllib.loads(statement)
                    break
                except tomllib.TOMLDecodeError:
                    continuation = next(lines, None)
                    if continuation is None:
                        raise
                    statement += continuation
            if not settings.keys() & fields.keys():
                keep.append(statement)
        merged = original[:header.start()] + snippet + "".join(keep)
    if tomllib.loads(merged) != expected:
        raise CoreError("invalid_config", "无法安全合并 TOML 表，请手动检查配置")
    return merged


def _write_config(path: Path, original: bytes | None, merged: bytes) -> Path | None:
    path.parent.mkdir(parents=True, exist_ok=True)
    backup = None
    staged = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    tmp = Path(staged.name)
    try:
        with staged:
            staged.write(merged)
        if original is not None:
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
            with tempfile.NamedTemporaryFile(
                dir=path.parent, prefix=f"{path.name}.{stamp}.", suffix=".bak", delete=False,
            ) as copy:
                backup = Path(copy.name)
                copy.write(original)
        if path.is_symlink() or (path.read_bytes() if path.exists() else None) != original:
            raise CoreError("config_changed", "配置文件已发生变化，请重新预览后再试")
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)
    return backup


def setup_agent_config(
    target: str,
    workspace: Path,
    *,
    config_path: Path | None = None,
    apply: bool = False,
    repo_root: Path | None = None,
) -> dict[str, Any]:
    """Preview only our patch. Never expose unrelated client settings in CLI output."""
    if target not in SUPPORTED_TARGETS:
        raise CoreError("invalid_request", f"不支持的 Agent：{target}")
    path = config_path if config_path is not None else Path.home() / _DEFAULT_PATHS[target]
    path = path.expanduser().absolute()
    bundle = render_agent_bundle(workspace, repo_root=repo_root)
    key = {"codex": "codex_toml_snippet", "opencode": "opencode_snippet"}.get(target, "mcp_json_snippet")
    preview = bundle[key]
    result = {
        "target": target, "config_path": str(path), "applied": False, "preview": preview, "backup_path": None,
    }
    if not apply:
        return result

    try:
        suffix = ".toml" if target == "codex" else ".json"
        if path.suffix.lower() != suffix or path.is_symlink() or (path.exists() and not path.is_file()):
            raise CoreError("invalid_request", f"请选择常规 {suffix} 文件，不能使用符号链接或目录")
        if path.resolve() == resolve_workspace_path(workspace) / "config.json":
            raise CoreError("invalid_request", "不能将工作区配置用作 Agent 配置")
        original = path.read_bytes() if path.exists() else None
        text = (original or b"").decode("utf-8-sig")
        if target == "codex":
            merged = _merge_toml(text.replace("\r\n", "\n"), preview)
            if "\r\n" in text:
                merged = merged.replace("\n", "\r\n")
        else:
            merged = _merge_json(text, preview)
        backup = _write_config(path, original, merged.encode("utf-8"))
    except (OSError, ValueError) as exc:
        raise CoreError("invalid_config", f"无法读取、合并或写入 Agent 配置：{exc}") from exc
    result.update(applied=True, backup_path=str(backup) if backup else None)
    return result
