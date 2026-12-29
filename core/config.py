"""Workspace configuration loader, presets, and .env secret isolation.

All personal data lives in an external `--workspace` directory (or the
`OFFER_PILOT_WORKSPACE` environment variable). Non-sensitive settings are stored
in `<WORKSPACE>/config.json`, while API keys are strictly isolated in OS
environment variables or `<WORKSPACE>/.env`.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
from typing import Any

from core.models import CoreError

ENV_WORKSPACE = "OFFER_PILOT_WORKSPACE"
ENV_MONITOR_ONLY = "OFFER_PILOT_MONITOR_ONLY"
ENV_MCP_LAZY = "OFFER_PILOT_MCP_LAZY"

ENV_KEY_RE = re.compile(r"^[A-Z][A-Z0-9_]{1,63}$")

WORKSPACE_SUBDIRS: tuple[str, ...] = (
    "profile",
    "jobs",
    "resumes",
    "interviews",
    "interviews/sessions",
    "distill",
    "distill/_cache/md",
    "board",
    "control",
    "control/receipts",
    "control/proposals",
)

WORKFLOW_TIERS: dict[str, dict[str, Any]] = {
    "lite": {
        "label": "轻量极简档（应届 / 实习 / 单简历）",
        "enabled_modules": {
            "evidence_ledger": False,
            "resume_tailoring": False,
            "knowledge_distill": False,
            "multi_agent_skills": False,
            "interview_review": True,
        },
    },
    "standard": {
        "label": "标准实用档（通用社招）",
        "enabled_modules": {
            "evidence_ledger": True,
            "resume_tailoring": True,
            "knowledge_distill": False,
            "multi_agent_skills": True,
            "interview_review": True,
        },
    },
    "pro": {
        "label": "全功能领航档（资深 / 多 Agent 全开）",
        "enabled_modules": {
            "evidence_ledger": True,
            "resume_tailoring": True,
            "knowledge_distill": True,
            "multi_agent_skills": True,
            "interview_review": True,
        },
    },
}

DEFAULT_CONFIG: dict[str, Any] = {
    "schema_version": "1.0",
    "profile_preset": "general_tech",
    "workflow_tier": "standard",
    "enabled_modules": {},
    "interaction_mode": "pilot_steward",
    "timezone": "Asia/Shanghai",
    "server": {
        "host": "127.0.0.1",
        "port": 19626,
    },
    "presets": {
        "general_tech": {
            "label": "泛研发 / 技术岗预设",
            "role_tracks": [
                "后端研发",
                "前端研发",
                "全栈研发",
                "AI / Agent 应用工程",
                "数据 / 算法工程",
                "测试 / 效能与运维",
            ],
            "risk_keywords": [
                "驻场外包",
                "人力派遣",
                "外派甲方",
                "长期驻外",
            ],
        },
        "product_ops": {
            "label": "产品 / 运营 / 交付预设",
            "role_tracks": [
                "B 端 / 企业级产品",
                "C 端 / 增长产品",
                "AI 产品与解决方案",
                "项目交付 / 客户成功",
                "业务运营 / 数据分析",
            ],
            "risk_keywords": [
                "驻场外包",
                "人力派遣",
                "电销地推",
                "纯提成无底薪",
            ],
        },
        "general_functions": {
            "label": "通用职能预设",
            "role_tracks": [
                "市场与品牌",
                "商务与大客户",
                "人力与组织发展",
                "财务与法务合规",
                "综合管理与战略",
            ],
            "risk_keywords": [
                "劳务派遣",
                "人力外包",
                "高额押金",
            ],
        },
    },
    "city_groups": {
        "北京": ["北京", "海淀", "朝阳", "望京", "中关村", "亦庄"],
        "上海": ["上海", "浦东", "张江", "徐汇", "静安", "漕河泾"],
        "深圳": ["深圳", "南山", "福田", "宝安", "科技园", "后海"],
        "广州": ["广州", "天河", "海珠", "琶洲", "黄埔"],
        "杭州": ["杭州", "余杭", "滨江", "西湖", "未来科技城"],
        "成都": ["成都", "高新", "天府新区", "锦江"],
        "远程 / 混合": ["远程", "居家办公", "Remote", "混合办公"],
    },
    "custom_role_tracks": [],
    "source_labels": [
        "manual",
        "csv_import",
        "markdown_import",
        "company_careers",
        "referral",
        "public_board",
    ],
    "sync": {
        "mode": "local_queue_cli",
        "monitor_only_env": ENV_MONITOR_ONLY,
    },
    "context_governance": {
        "auto_compact_after_batch": True,
        "soft_turn_threshold": 15,
        "soft_job_detail_threshold": 5,
        "memory_max_lines": 80,
        "handbook_max_lines": 200,
    },
    "ai_providers": {
        "clipboard_manual": {
            "type": "clipboard_handoff",
            "fence_tag": "OFFER_PILOT_RESULT",
            "require_preview_confirm": True,
        },
        "doubao_ark_api": {
            "type": "openai_compatible",
            "base_url": "https://ark.cn-beijing.volces.com/api/v3",
            "api_key_env": "ARK_API_KEY",
            "model": "doubao-1-5-pro-32k",
            "timeout_sec": 90,
        },
        "deepseek_api": {
            "type": "openai_compatible",
            "base_url": "https://api.deepseek.com/v1",
            "api_key_env": "DEEPSEEK_API_KEY",
            "model": "deepseek-chat",
            "timeout_sec": 90,
        },
        "qwen_bailian_api": {
            "type": "openai_compatible",
            "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
            "api_key_env": "DASHSCOPE_API_KEY",
            "model": "qwen-plus",
            "timeout_sec": 90,
        },
        "local_ollama": {
            "type": "openai_compatible",
            "base_url": "http://127.0.0.1:11434/v1",
            "api_key_env": "",
            "model": "qwen2.5:14b",
            "timeout_sec": 120,
        },
        "local_codex_cli": {
            "type": "local_cli",
            "preset": "codex_cli",
            "enabled": False,
            "sandbox_policy": "workspace_readonly",
            "allow_network_write": False,
            "timeout_sec": 180,
        },
    },
    "ai_routing": {
        "default": "clipboard_manual",
        "job_collect": "clipboard_manual",
        "job_match": "clipboard_manual",
        "job_distill": "clipboard_manual",
        "job_profile": "clipboard_manual",
        "job_resume": "clipboard_manual",
        "job_interview": "clipboard_manual",
        "job_board": "clipboard_manual",
    },
}


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = copy.deepcopy(base)
    for key, val in override.items():
        if isinstance(val, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], val)
        else:
            merged[key] = copy.deepcopy(val)
    return merged


@dataclass(frozen=True)
class WorkspacePaths:
    root: Path

    @property
    def config_file(self) -> Path:
        return self.root / "config.json"

    @property
    def env_file(self) -> Path:
        return self.root / ".env"

    @property
    def db_file(self) -> Path:
        return self.root / "board" / "tracker.sqlite3"

    @property
    def interviews_file(self) -> Path:
        return self.root / "interviews" / "interviews.json"

    @property
    def profile_file(self) -> Path:
        return self.root / "profile" / "candidate_profile.json"

    @property
    def target_file(self) -> Path:
        return self.root / "profile" / "career_target.json"

    @property
    def memory_file(self) -> Path:
        return self.root / "control" / "MEMORY.md"


def resolve_workspace_path(workspace: str | Path | None = None) -> Path:
    """Resolve and validate the workspace path from CLI arg or env var."""
    raw = str(workspace).strip() if workspace is not None else os.environ.get(ENV_WORKSPACE, "").strip()
    if not raw:
        raise CoreError(
            "workspace_required",
            f"请通过 --workspace 或环境变量 {ENV_WORKSPACE} 指定外部工作区目录",
            status_code=400,
        )
    path = Path(raw).expanduser().resolve()
    return path


def is_monitor_only() -> bool:
    return os.environ.get(ENV_MONITOR_ONLY, "").strip().lower() in ("1", "true", "yes")


def load_dotenv(env_path: Path) -> dict[str, str]:
    """Parse a simple KEY=VALUE .env file without mutating os.environ."""
    result: dict[str, str] = {}
    if not env_path.is_file():
        return result
    for raw_line in env_path.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
            val = val[1:-1]
        if ENV_KEY_RE.fullmatch(key):
            result[key] = val
    return result


def set_secret(workspace: Path, env_key: str, secret_value: str) -> None:
    """Write or update a single secret key in `<WORKSPACE>/.env` atomically."""
    key = env_key.strip()
    if not ENV_KEY_RE.fullmatch(key):
        raise CoreError("invalid_request", f"无效的环境变量名：{env_key}")
    if "\n" in secret_value or "\r" in secret_value:
        raise CoreError("invalid_request", "密钥值不允许包含换行符")
    env_path = WorkspacePaths(workspace).env_file
    env_path.parent.mkdir(parents=True, exist_ok=True)
    existing = load_dotenv(env_path)
    if secret_value == "":
        existing.pop(key, None)
    else:
        existing[key] = secret_value
    lines = [
        "# OfferPilot local secrets (NEVER commit to Git)",
        *(f"{k}={v}" for k, v in sorted(existing.items())),
        "",
    ]
    tmp = env_path.with_suffix(".env.tmp")
    tmp.write_text("\n".join(lines), encoding="utf-8")
    tmp.replace(env_path)


def resolve_secret(workspace: Path, env_key: str) -> str:
    """Resolve an API key from OS environment first, then `<WORKSPACE>/.env`."""
    key = (env_key or "").strip()
    if not key:
        return ""
    if key in os.environ and os.environ[key].strip():
        return os.environ[key].strip()
    return load_dotenv(WorkspacePaths(workspace).env_file).get(key, "").strip()


def mask_secret(secret: str) -> str:
    if not secret:
        return ""
    if len(secret) <= 8:
        return "*" * len(secret)
    return f"{secret[:3]}...{secret[-4:]}"


def _reject_inline_secrets(config: dict[str, Any]) -> None:
    providers = config.get("ai_providers")
    if not isinstance(providers, dict):
        return
    for name, item in providers.items():
        if isinstance(item, dict) and item.get("api_key"):
            raise CoreError(
                "secret_in_config",
                f"Provider `{name}` 禁止在 config.json 中明文存放 api_key，请使用 api_key_env 并将密钥写入 .env",
                status_code=400,
            )


def load_config(workspace: Path) -> dict[str, Any]:
    """Load `<WORKSPACE>/config.json` merged over built-in defaults."""
    paths = WorkspacePaths(workspace)
    if not paths.config_file.is_file():
        return copy.deepcopy(DEFAULT_CONFIG)
    try:
        raw = json.loads(paths.config_file.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise CoreError("invalid_config", f"无法解析工作区配置文件：{exc}") from exc
    if not isinstance(raw, dict):
        raise CoreError("invalid_config", "config.json 顶层必须为 JSON 对象")
    _reject_inline_secrets(raw)
    merged = _deep_merge(DEFAULT_CONFIG, raw)
    # Enforce loopback-only host for local server security.
    host = str(merged.get("server", {}).get("host", "127.0.0.1")).strip()
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise CoreError("insecure_host", "本地服务仅允许监听 127.0.0.1 / localhost")
    return merged


def save_config(workspace: Path, config: dict[str, Any]) -> dict[str, Any]:
    """Validate and atomically persist `<WORKSPACE>/config.json`."""
    _reject_inline_secrets(config)
    merged = _deep_merge(DEFAULT_CONFIG, config)
    host = str(merged.get("server", {}).get("host", "127.0.0.1")).strip()
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise CoreError("insecure_host", "本地服务仅允许监听 127.0.0.1 / localhost")
    paths = WorkspacePaths(workspace)
    paths.root.mkdir(parents=True, exist_ok=True)
    tmp = paths.config_file.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(merged, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(paths.config_file)
    return merged


def resolve_enabled_modules(cfg: dict[str, Any]) -> dict[str, bool]:
    """Apply only explicit boolean overrides, leaving the preset intact."""
    tier = WORKFLOW_TIERS.get(str(cfg.get("workflow_tier")), WORKFLOW_TIERS["standard"])
    modules = tier["enabled_modules"].copy()
    overrides = cfg.get("enabled_modules")
    if isinstance(overrides, dict):
        for name, value in overrides.items():
            if name in modules and isinstance(value, bool):
                modules[name] = value
    return modules


def active_role_tracks(config: dict[str, Any]) -> list[str]:
    preset_key = str(config.get("profile_preset") or "general_tech")
    presets = config.get("presets") or {}
    preset = presets.get(preset_key) or {}
    tracks = list(preset.get("role_tracks") or [])
    for extra in config.get("custom_role_tracks") or []:
        if isinstance(extra, str) and extra.strip() and extra.strip() not in tracks:
            tracks.append(extra.strip())
    return tracks


def classify_city(location: str, config: dict[str, Any]) -> str:
    """Map raw location string into configured city group (or fallback text)."""
    text = (location or "").strip()
    if not text:
        return "未注明"
    lowered = text.lower()
    city_groups = config.get("city_groups") or {}
    for group_name, aliases in city_groups.items():
        if not isinstance(aliases, list):
            continue
        for alias in aliases:
            if isinstance(alias, str) and alias.strip() and alias.strip().lower() in lowered:
                return str(group_name)
    return text.split("·")[0].split("-")[0].strip() or text


def init_workspace(
    workspace: Path,
    *,
    preset: str = "general_tech",
    tier: str = "standard",
    force_config: bool = False,
) -> dict[str, Any]:
    """Initialize a brand-new external OfferPilot workspace cleanly."""
    from core.db import initialize_database

    if preset not in DEFAULT_CONFIG["presets"]:
        allowed = ", ".join(sorted(DEFAULT_CONFIG["presets"]))
        raise CoreError("invalid_request", f"未知预设 `{preset}`，可选：{allowed}")
    if tier not in WORKFLOW_TIERS:
        raise CoreError("invalid_request", f"未知工作流档位 `{tier}`，可选：{', '.join(WORKFLOW_TIERS)}")

    paths = WorkspacePaths(workspace)
    paths.root.mkdir(parents=True, exist_ok=True)
    for rel in WORKSPACE_SUBDIRS:
        (paths.root / rel).mkdir(parents=True, exist_ok=True)

    if force_config or not paths.config_file.is_file():
        cfg = copy.deepcopy(DEFAULT_CONFIG)
        cfg["profile_preset"] = preset
        cfg["workflow_tier"] = tier
        save_config(workspace, cfg)
    else:
        cfg = load_config(workspace)

    if not paths.interviews_file.is_file():
        paths.interviews_file.write_text(
            json.dumps({"schema_version": "1.0", "jobs": {}}, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    if not paths.profile_file.is_file():
        paths.profile_file.write_text(
            json.dumps(
                {
                    "schema_version": "1.0",
                    "profile_status": "pending_reverification",
                    "facts": [],
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )

    if not paths.target_file.is_file():
        paths.target_file.write_text(
            json.dumps(
                {
                    "schema_version": "1.0",
                    "preset": cfg.get("profile_preset", preset),
                    "target_roles": active_role_tracks(cfg),
                    "application_policy": {"requires_user_approval": True},
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )

    if not paths.memory_file.is_file():
        paths.memory_file.write_text(
            "# 求职管家 · 极薄热记忆（MEMORY，硬控 ≤80 行）\n\n"
            f"- **画像状态**：`pending_reverification`\n"
            f"- **当前预设**：`{cfg.get('profile_preset', preset)}`\n\n"
            "## 待你拍板（Needs You）\n"
            "1. 核对 config.json 城市与目标方向，开始整理个人事实台账或导入第一条岗位。\n",
            encoding="utf-8",
        )

    db_info = initialize_database(paths.db_file)
    return {
        "workspace": str(paths.root),
        "preset": cfg.get("profile_preset"),
        "workflow_tier": cfg["workflow_tier"],
        "config": str(paths.config_file),
        "database": db_info,
    }
