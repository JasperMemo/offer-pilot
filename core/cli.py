"""Unified `offer-pilot` command-line interface (Python stdlib only)."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

from core import __version__
from core.agent_setup import SUPPORTED_TARGETS, setup_agent_config
from core.clipboard_protocol import build_task_packet, parse_result_packet
from core.config import WORKFLOW_TIERS, init_workspace, resolve_workspace_path
from core.db import backup_workspace
from core.engine import OfferPilotEngine
from core.mcp_server import OfferPilotMCPServer
from core.models import CoreError
from core.providers import ProviderRouter


def _print_json(data: Any, *, stream: Any = None) -> None:
    target = stream or sys.stdout
    target.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="offer-pilot",
        description="OfferPilot — Local-First, Human-in-the-Loop AI Job Search OS CLI",
    )
    parser.add_argument("--version", action="version", version=f"offer-pilot {__version__}")
    parser.add_argument("--workspace", help="外部个人工作区目录（或设置 OFFER_PILOT_WORKSPACE）")

    sub = parser.add_subparsers(dest="command", required=True)

    # init
    p_init = sub.add_parser("init", help="初始化外部工作区目录、config.json 与 SQLite WAL 库")
    p_init.add_argument("--workspace", dest="sub_workspace", help="工作区目录")
    p_init.add_argument(
        "--preset",
        default="general_tech",
        choices=("general_tech", "product_ops", "general_functions"),
        help="行业与方向预设模板",
    )
    p_init.add_argument("--tier", choices=tuple(WORKFLOW_TIERS), default="standard", help="工作流档位")
    p_init.add_argument("--force-config", action="store_true", help="重置 config.json 为选定预设")

    p_setup = sub.add_parser("setup-agent", allow_abbrev=False, help="预览或安装本机 Agent 的 MCP 配置")
    p_setup.add_argument("--target", choices=SUPPORTED_TARGETS, required=True)
    p_setup.add_argument("--workspace", dest="sub_workspace", help="工作区目录")
    p_setup.add_argument("--config-path", type=Path, help="指定客户端配置文件路径")
    p_setup.add_argument("--apply", action="store_true", help="备份现有配置并写入，默认仅预览")

    # status
    p_status = sub.add_parser("status", help="查看工作区概况、岗位统计与 AI Provider 就绪状态")
    p_status.add_argument("--workspace", dest="sub_workspace", help="工作区目录")

    # jd get / put
    p_jd = sub.add_parser("jd", help="统一读写岗位 JD 正文（missing / partial / ready / conflict）")
    p_jd.add_argument("--workspace", dest="sub_workspace", help="工作区目录")
    jd_sub = p_jd.add_subparsers(dest="jd_cmd", required=True)
    p_jd_get = jd_sub.add_parser("get", help="读取岗位 JD")
    p_jd_get.add_argument("job_id", help="岗位主 ID 或已核实别名")
    p_jd_put = jd_sub.add_parser("put", help="从 stdin UTF-8 JSON 写入岗位 JD")
    p_jd_put.add_argument("job_id", help="岗位主 ID 或已核实别名")

    # sync pull / ack
    p_sync = sub.add_parser("sync", help="纯本地增量同步队列（供任意 AI Agent 按需消费）")
    p_sync.add_argument("--workspace", dest="sub_workspace", help="工作区目录")
    sync_sub = p_sync.add_subparsers(dest="sync_cmd", required=True)
    p_sync_pull = sync_sub.add_parser("pull", help="按只读游标拉取待同步变更摘要")
    p_sync_pull.add_argument("--limit", type=int, default=50, help="单次拉取最大条数")
    p_sync_ack = sync_sub.add_parser("ack", help="确认消费至指定游标")
    p_sync_ack.add_argument("cursor", type=int, help="next_cursor 整数游标")

    # mcp
    p_mcp = sub.add_parser("mcp", help="启动零依赖 stdio JSON-RPC MCP Server")
    p_mcp.add_argument("--workspace", dest="sub_workspace", help="工作区目录")
    p_mcp.add_argument("--eager", action="store_true", help="禁用懒加载，启动即暴露全量工具")

    # clipboard export / parse
    p_clip = sub.add_parser("clipboard", help="剪贴板双向回环（面向豆包/Kimi/DeepSeek 网页版）")
    p_clip.add_argument("--workspace", dest="sub_workspace", help="工作区目录")
    clip_sub = p_clip.add_subparsers(dest="clip_cmd", required=True)
    p_clip_exp = clip_sub.add_parser("export", help="导出带 OFFER_PILOT_RESULT 围栏要求的任务提示词包")
    p_clip_exp.add_argument("job_id", help="岗位主 ID 或别名")
    p_clip_exp.add_argument(
        "--schema",
        default="job_match_v1",
        choices=("job_match_v1", "greeting_draft_v1", "interview_prep_v1"),
    )
    p_clip_parse = clip_sub.add_parser("parse", help="从 stdin 容错解析 AI 回复的 OFFER_PILOT_RESULT")
    p_clip_parse.add_argument("--job-id", default=None, help="期望校验的岗位主 ID（防串岗）")

    # import
    p_imp = sub.add_parser("import", help="合规导入本地岗位文件（JSON / JSONL / CSV / XLSX / Markdown / 文本）")
    p_imp.add_argument("file", help="待导入的本地文件路径")
    p_imp.add_argument("--workspace", dest="sub_workspace", help="工作区目录")
    p_imp.add_argument("--format", dest="fmt", choices=("json", "jsonl", "csv", "xlsx", "md", "markdown", "txt"), default=None)
    p_imp.add_argument("--dry-run", action="store_true", help="只读预演去重与风险标注，不写数据库")
    p_imp.add_argument("--no-shortlist", action="store_true", help="跳过导出 shortlist.jsonl 与 shortlist.md")

    # backup
    p_bak = sub.add_parser("backup", help="一致性备份 SQLite WAL 数据库与工作区明文文档")
    p_bak.add_argument("--workspace", dest="sub_workspace", help="工作区目录")
    p_bak.add_argument("--out", required=True, help="空备份目标目录")
    p_bak.add_argument("--include-secrets", action="store_true", help="是否包含 .env 密钥文件（默认排除）")

    # serve
    p_serve = sub.add_parser("serve", help="启动本地轻量 Web 看板（仅监听 127.0.0.1）")
    p_serve.add_argument("--workspace", dest="sub_workspace", help="工作区目录（留空则可在网页首页冷启动引导初始化）")
    p_serve.add_argument("--port", type=int, default=None, help="覆盖监听端口（固定绑定 127.0.0.1）")
    p_serve.add_argument("--no-browser", action="store_true", help="启动后不自动打开浏览器")

    return parser


def _resolve_ws(args: argparse.Namespace) -> Path:
    raw = getattr(args, "sub_workspace", None) or getattr(args, "workspace", None)
    return resolve_workspace_path(raw)


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "init":
            ws = _resolve_ws(args)
            res = init_workspace(ws, preset=args.preset, tier=args.tier, force_config=args.force_config)
            _print_json(res)
            return 0

        if args.command == "setup-agent":
            _print_json(setup_agent_config(
                args.target, _resolve_ws(args), config_path=args.config_path, apply=args.apply,
            ))
            return 0

        if args.command == "status":
            ws = _resolve_ws(args)
            engine = OfferPilotEngine(ws, auto_init=False)
            board = engine.list_board()
            router = ProviderRouter(ws, engine.config)
            _print_json({
                "workspace": str(ws),
                "preset": engine.config.get("profile_preset"),
                "job_count": len(board["jobs"]),
                "open_todo_count": len(board["todos"]),
                "sync_pending_count": board["sync_pending_count"],
                "providers": router.list_provider_status(),
            })
            return 0

        if args.command == "jd":
            ws = _resolve_ws(args)
            engine = OfferPilotEngine(ws, auto_init=False)
            if args.jd_cmd == "get":
                _print_json(engine.jd_get(args.job_id))
                return 0
            raw_stdin = sys.stdin.read()
            try:
                payload = json.loads(raw_stdin)
            except ValueError as exc:
                raise CoreError("invalid_request", f"stdin JSON 解析失败：{exc}") from exc
            if not isinstance(payload, dict):
                raise CoreError("invalid_request", "stdin 必须为 JSON 对象")
            res = engine.jd_put(
                args.job_id,
                body=str(payload.get("body") or ""),
                revision=int(payload.get("revision", -1)),
                source=str(payload.get("source") or ""),
                source_ref=str(payload.get("source_ref") or ""),
                replace=bool(payload.get("replace", False)),
            )
            _print_json(res)
            return 0

        if args.command == "sync":
            ws = _resolve_ws(args)
            engine = OfferPilotEngine(ws, auto_init=False)
            if args.sync_cmd == "pull":
                _print_json(engine.sync_pull(limit=args.limit))
                return 0
            _print_json(engine.sync_ack(args.cursor))
            return 0

        if args.command == "mcp":
            ws = _resolve_ws(args)
            server = OfferPilotMCPServer(ws, lazy=(False if args.eager else None))
            return server.serve_stdio()

        if args.command == "clipboard":
            ws = _resolve_ws(args)
            if args.clip_cmd == "export":
                engine = OfferPilotEngine(ws, auto_init=False)
                detail = engine.get_job_detail(args.job_id)
                packet = build_task_packet(
                    schema=args.schema,
                    job=detail["job"],
                    jd_body=detail["jd"]["body"],
                )
                _print_json(packet)
                return 0
            raw = sys.stdin.read()
            _print_json(parse_result_packet(raw, expected_job_id=args.job_id))
            return 0

        if args.command == "import":
            from collectors.normalizer import import_file_to_workspace

            ws = _resolve_ws(args)
            res = import_file_to_workspace(
                ws,
                Path(args.file),
                fmt=args.fmt,
                dry_run=bool(args.dry_run),
                write_shortlist=not bool(args.no_shortlist),
            )
            _print_json(res)
            return 0

        if args.command == "backup":
            ws = _resolve_ws(args)
            _print_json(backup_workspace(ws, Path(args.out), include_secrets=args.include_secrets))
            return 0

        if args.command == "serve":
            from dashboard.server import run_server

            raw_ws = getattr(args, "sub_workspace", None) or getattr(args, "workspace", None)
            ws_arg = Path(raw_ws) if raw_ws else None
            return run_server(ws_arg, port=args.port, open_browser=not bool(args.no_browser))

        raise CoreError("invalid_request", f"未知子命令：{args.command}")
    except CoreError as exc:
        _print_json(exc.to_dict(), stream=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
