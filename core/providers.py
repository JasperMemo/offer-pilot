"""Pluggable AI provider runtime with strict local_cli security guardrails.

Supports three compliant channels:
1. `clipboard_handoff`: zero-config prompt packet export for Doubao / Kimi / DeepSeek web chat
2. `openai_compatible`: standard OpenAI `/chat/completions` over TLS (keys resolved from env/.env only)
3. `local_cli`: invoke user's locally authenticated official CLI harness with workspace-only guardrails

OfferPilot NEVER embeds reverse-proxy / cookie-scraping / auth-bypass code.
"""
from __future__ import annotations

import json
from pathlib import Path
import ssl
import subprocess
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from core.config import load_config, resolve_secret
from core.mask import clean_text
from core.models import CoreError

LOCAL_CLI_PRESETS: dict[str, list[str]] = {
    "codex_cli": ["codex", "exec", "--sandbox", "read-only", "-"],
    "claude_code": ["claude", "-p", "--output-format", "text"],
    "opencode_cli": ["opencode", "run"],
    "gemini_cli": ["gemini", "-p", "-"],
}

FORBIDDEN_CLI_FLAGS = frozenset({
    "--dangerously-bypass-approvals-and-sandbox",
    "--dangerously-skip-permissions",
    "--yolo",
})


def _validate_cli_command(cmd: list[str], provider_cfg: dict[str, Any]) -> list[str]:
    if not isinstance(cmd, list) or not cmd or not all(isinstance(part, str) and part.strip() for part in cmd):
        raise CoreError("invalid_config", "local_cli 命令配置必须为非空字符串数组")
    for token in cmd:
        if token.strip().lower() in FORBIDDEN_CLI_FLAGS:
            raise CoreError(
                "unsafe_cli_flag",
                f"安全护栏已拦截高危参数：{token}（local_cli 默认限定只读或工作区沙箱）",
                status_code=403,
            )
    if provider_cfg.get("allow_network_write") is True:
        raise CoreError(
            "unsafe_cli_policy",
            "安全护栏禁止 local_cli 开启 allow_network_write（严禁自动投递或外部写操作）",
            status_code=403,
        )
    return [part.strip() for part in cmd]


class ProviderRouter:
    """Resolve and execute configured AI providers per role."""

    def __init__(self, workspace: Path, config: dict[str, Any] | None = None) -> None:
        self.workspace = workspace.expanduser().resolve()
        self.config = config if config is not None else load_config(self.workspace)

    def resolve_provider(self, role: str = "default") -> tuple[str, dict[str, Any]]:
        routing = self.config.get("ai_routing") or {}
        providers = self.config.get("ai_providers") or {}
        name = str(routing.get(role) or routing.get("default") or "clipboard_manual")
        cfg = providers.get(name)
        if not isinstance(cfg, dict):
            raise CoreError("provider_not_found", f"未找到已配置的 AI Provider：{name}")
        return name, cfg

    def list_provider_status(self) -> list[dict[str, Any]]:
        """Return safe status metadata for UI/CLI without ever exposing raw keys."""
        providers = self.config.get("ai_providers") or {}
        out: list[dict[str, Any]] = []
        for name, cfg in providers.items():
            if not isinstance(cfg, dict):
                continue
            ptype = str(cfg.get("type") or "")
            ready = False
            if ptype == "clipboard_handoff":
                ready = True
            elif ptype == "openai_compatible":
                env_name = str(cfg.get("api_key_env") or "").strip()
                ready = (not env_name) or bool(resolve_secret(self.workspace, env_name))
            elif ptype == "local_cli":
                ready = bool(cfg.get("enabled", False))
            out.append({
                "name": name,
                "type": ptype,
                "model": str(cfg.get("model") or cfg.get("preset") or ""),
                "ready": ready,
            })
        return out

    def invoke(
        self,
        *,
        prompt: str,
        system_prompt: str = "",
        role: str = "default",
        provider_name: str | None = None,
    ) -> dict[str, Any]:
        """Dispatch a text task through the selected compliant provider."""
        if provider_name:
            providers = self.config.get("ai_providers") or {}
            cfg = providers.get(provider_name)
            if not isinstance(cfg, dict):
                raise CoreError("provider_not_found", f"未找到 Provider：{provider_name}")
            name = provider_name
        else:
            name, cfg = self.resolve_provider(role)

        ptype = str(cfg.get("type") or "")
        if ptype == "clipboard_handoff":
            return {
                "provider": name,
                "mode": "clipboard_handoff",
                "output": prompt,
                "requires_manual_paste": True,
            }
        if ptype == "openai_compatible":
            return self._invoke_openai_compatible(name, cfg, prompt=prompt, system_prompt=system_prompt)
        if ptype == "local_cli":
            return self._invoke_local_cli(name, cfg, prompt=prompt, system_prompt=system_prompt)
        raise CoreError("invalid_config", f"不支持的 Provider 类型：{ptype}")

    def _invoke_openai_compatible(
        self,
        name: str,
        cfg: dict[str, Any],
        *,
        prompt: str,
        system_prompt: str,
    ) -> dict[str, Any]:
        base_url = str(cfg.get("base_url") or "").strip().rstrip("/")
        model = str(cfg.get("model") or "").strip()
        if not base_url.startswith(("http://", "https://")) or not model:
            raise CoreError("invalid_config", f"Provider `{name}` 缺少合法 base_url 或 model")
        env_key = str(cfg.get("api_key_env") or "").strip()
        api_key = resolve_secret(self.workspace, env_key) if env_key else ""
        if env_key and not api_key:
            raise CoreError(
                "missing_api_key",
                f"Provider `{name}` 尚未配置密钥（环境变量或 <WORKSPACE>/.env 中的 {env_key}）",
                status_code=400,
            )

        messages: list[dict[str, str]] = []
        if system_prompt.strip():
            messages.append({"role": "system", "content": system_prompt.strip()})
        messages.append({"role": "user", "content": prompt})

        body = json.dumps({"model": model, "messages": messages}, ensure_ascii=False).encode("utf-8")
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

        req = Request(f"{base_url}/chat/completions", data=body, headers=headers, method="POST")
        timeout = max(5, min(int(cfg.get("timeout_sec") or 90), 300))
        ctx = ssl.create_default_context()
        try:
            with urlopen(req, timeout=timeout, context=ctx) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
        except HTTPError as exc:
            raise CoreError("provider_http_error", f"Provider `{name}` 返回 HTTP {exc.code}", status_code=502) from exc
        except URLError as exc:
            raise CoreError("provider_network_error", f"无法连接 Provider `{name}`：{exc.reason}", status_code=502) from exc

        try:
            parsed = json.loads(raw)
            content = str(parsed["choices"][0]["message"]["content"])
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise CoreError("provider_bad_response", f"Provider `{name}` 返回格式异常", status_code=502) from exc
        return {
            "provider": name,
            "mode": "openai_compatible",
            "model": model,
            "output": content,
            "requires_manual_paste": False,
        }

    def _invoke_local_cli(
        self,
        name: str,
        cfg: dict[str, Any],
        *,
        prompt: str,
        system_prompt: str,
    ) -> dict[str, Any]:
        if not cfg.get("enabled", False):
            raise CoreError(
                "provider_disabled",
                f"本地 CLI Provider `{name}` 默认未启用，请在 config.json 中显式设置 enabled=true",
            )
        preset = str(cfg.get("preset") or "").strip()
        cmd = cfg.get("command") or LOCAL_CLI_PRESETS.get(preset)
        validated_cmd = _validate_cli_command(cmd, cfg)
        timeout = max(10, min(int(cfg.get("timeout_sec") or 180), 600))
        full_prompt = f"{system_prompt.strip()}\n\n{prompt}" if system_prompt.strip() else prompt

        try:
            proc = subprocess.run(
                validated_cmd,
                input=full_prompt,
                cwd=str(self.workspace),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                check=False,
            )
        except FileNotFoundError as exc:
            raise CoreError(
                "cli_not_found",
                f"本机未找到命令 `{validated_cmd[0]}`，请确认对应 CLI Harness 已安装并加入 PATH",
                status_code=502,
            ) from exc
        except subprocess.TimeoutExpired as exc:
            raise CoreError("cli_timeout", f"本地 CLI `{name}` 执行超时（{timeout}s）", status_code=504) from exc

        if proc.returncode != 0:
            err_tail = clean_text(proc.stderr or proc.stdout, max_len=300)
            raise CoreError(
                "cli_failed",
                f"本地 CLI `{name}` 退出码 {proc.returncode}：{err_tail}",
                status_code=502,
            )
        return {
            "provider": name,
            "mode": "local_cli",
            "output": proc.stdout,
            "requires_manual_paste": False,
        }
