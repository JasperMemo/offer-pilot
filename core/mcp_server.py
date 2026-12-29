"""Zero-dependency JSON-RPC 2.0 over stdio MCP Server for OfferPilot.

Features:
- Pure Python 3.11+ stdlib (no third-party MCP SDK required)
- Lazy tool loading (`OFFER_PILOT_MCP_LAZY=1`) to keep client context slim
- Monitor-only read-only isolation (`OFFER_PILOT_MONITOR_ONLY=1`)
- All mutations route through `OfferPilotEngine` state-machine protections
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
from typing import Any, TextIO

from core import __version__
from core.clipboard_protocol import build_task_packet, parse_result_packet
from core.config import ENV_MCP_LAZY, is_monitor_only
from core.engine import OfferPilotEngine
from core.models import CoreError

PROTOCOL_VERSION = "2024-11-05"

CORE_TOOLS: list[dict[str, Any]] = [
    {
        "name": "offer_pilot_load",
        "description": "按需展开 OfferPilot 完整工具集（默认懒加载模式仅暴露最小高频入口以节省上下文）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "scope": {"type": "string", "enum": ["full", "monitor"], "default": "full"}
            },
        },
    },
    {
        "name": "board_summary",
        "description": "获取看板岗位摘要、未结待办列表与待同步变更计数（只读）。",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "sync_pull",
        "description": "按只读游标拉取本地增量同步队列中用户已确认的变更摘要。",
        "inputSchema": {
            "type": "object",
            "properties": {"limit": {"type": "integer", "minimum": 1, "maximum": 200, "default": 50}},
        },
    },
]

FULL_EXTRA_TOOLS: list[dict[str, Any]] = [
    {
        "name": "job_detail",
        "description": "读取单个岗位详情、当前 JD 状态与正文、未结待办及最近历史（支持主键或已核实别名）。",
        "inputSchema": {
            "type": "object",
            "required": ["job_id"],
            "properties": {"job_id": {"type": "string"}},
        },
    },
    {
        "name": "jd_get",
        "description": "通过统一逻辑入口读取岗位 JD 正文、修订号与四态状态（missing/partial/ready/conflict）。",
        "inputSchema": {
            "type": "object",
            "required": ["job_id"],
            "properties": {"job_id": {"type": "string"}},
        },
    },
    {
        "name": "jd_put",
        "description": "通过统一逻辑入口写入或补全岗位 JD；自动写入仅补缺，相异完整正文进入 conflict 待本人裁决。",
        "inputSchema": {
            "type": "object",
            "required": ["job_id", "body", "revision", "source"],
            "properties": {
                "job_id": {"type": "string"},
                "body": {"type": "string"},
                "revision": {"type": "integer", "minimum": 0},
                "source": {"type": "string", "enum": ["user", "user_image", "feed", "mail", "platform", "task"]},
                "source_ref": {"type": "string"},
                "replace": {"type": "boolean", "default": False},
            },
        },
    },
    {
        "name": "job_upsert",
        "description": "登记或安全补空一条岗位（禁止仅按公司名或相似标题自动合并）。",
        "inputSchema": {
            "type": "object",
            "required": ["company", "title"],
            "properties": {
                "company": {"type": "string"},
                "title": {"type": "string"},
                "source_url": {"type": "string"},
                "channel": {"type": "string"},
                "platform_job_id": {"type": "string"},
                "location": {"type": "string"},
                "salary_text": {"type": "string"},
                "role_track": {"type": "string"},
            },
        },
    },
    {
        "name": "propose_change",
        "description": "为高风险变更（改期/取消面试/结束岗位/冲突）生成待本人确认提议，不覆写原安排。",
        "inputSchema": {
            "type": "object",
            "required": ["job_id", "kind", "event_key", "title", "before_text", "proposed_text"],
            "properties": {
                "job_id": {"type": "string"},
                "kind": {"type": "string", "enum": ["change_time", "cancel_interview", "close_job", "resolve_conflict"]},
                "event_key": {"type": "string"},
                "title": {"type": "string"},
                "before_text": {"type": "string"},
                "proposed_text": {"type": "string"},
                "source": {"type": "string"},
            },
        },
    },
    {
        "name": "sync_ack",
        "description": "提交本地增量同步队列的游标消费确认（幂等）。",
        "inputSchema": {
            "type": "object",
            "required": ["cursor"],
            "properties": {"cursor": {"type": "integer", "minimum": 0}},
        },
    },
    {
        "name": "clipboard_export",
        "description": "为外部聊天 AI（如豆包/Kimi/DeepSeek 网页版）生成带 OFFER_PILOT_RESULT 围栏要求的精简任务包。",
        "inputSchema": {
            "type": "object",
            "required": ["job_id"],
            "properties": {
                "job_id": {"type": "string"},
                "schema": {"type": "string", "enum": ["job_match_v1", "greeting_draft_v1", "interview_prep_v1"], "default": "job_match_v1"},
                "profile_summary": {"type": "string"},
            },
        },
    },
    {
        "name": "clipboard_parse",
        "description": "容错解析外部网页 AI 返回的 OFFER_PILOT_RESULT 回执并生成待确认预览对象（不静默写入）。",
        "inputSchema": {
            "type": "object",
            "required": ["raw_text"],
            "properties": {
                "raw_text": {"type": "string"},
                "expected_job_id": {"type": "string"},
            },
        },
    },
]

READONLY_TOOL_NAMES = frozenset({"offer_pilot_load", "board_summary", "sync_pull", "job_detail", "jd_get", "clipboard_export", "clipboard_parse"})


class OfferPilotMCPServer:
    """Stateful single-session JSON-RPC 2.0 MCP handler."""

    def __init__(self, workspace: str | Path, *, lazy: bool | None = None) -> None:
        self.engine = OfferPilotEngine(workspace, auto_init=True)
        if lazy is None:
            env_val = os.environ.get(ENV_MCP_LAZY, "1").strip().lower()
            self.lazy = env_val not in ("0", "false", "no")
        else:
            self.lazy = lazy
        self.loaded_scope = "core" if self.lazy else "full"

    def _visible_tools(self) -> list[dict[str, Any]]:
        tools = list(CORE_TOOLS)
        if self.loaded_scope in ("full", "monitor"):
            tools.extend(FULL_EXTRA_TOOLS)
        if is_monitor_only() or self.loaded_scope == "monitor":
            tools = [t for t in tools if t["name"] in READONLY_TOOL_NAMES]
        return tools

    def _call_tool(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        if name == "offer_pilot_load":
            scope = str(args.get("scope") or "full")
            if scope not in ("full", "monitor"):
                raise CoreError("invalid_request", f"无效 scope：{scope}")
            self.loaded_scope = "monitor" if is_monitor_only() else scope
            return {
                "loaded_scope": self.loaded_scope,
                "monitor_only": is_monitor_only(),
                "tools": [t["name"] for t in self._visible_tools()],
            }
        if name == "board_summary":
            return self.engine.list_board()
        if name == "sync_pull":
            return self.engine.sync_pull(limit=int(args.get("limit") or 50))
        if name == "sync_ack":
            return self.engine.sync_ack(int(args["cursor"]))
        if name == "job_detail":
            return self.engine.get_job_detail(str(args["job_id"]))
        if name == "jd_get":
            return self.engine.jd_get(str(args["job_id"]))
        if name == "jd_put":
            return self.engine.jd_put(
                str(args["job_id"]),
                body=str(args["body"]),
                revision=int(args["revision"]),
                source=str(args["source"]),
                source_ref=str(args.get("source_ref") or ""),
                replace=bool(args.get("replace", False)),
            )
        if name == "job_upsert":
            return self.engine.upsert_job(
                company=str(args["company"]),
                title=str(args["title"]),
                source_url=str(args.get("source_url") or ""),
                channel=str(args.get("channel") or "manual"),
                platform_job_id=str(args.get("platform_job_id") or ""),
                location=str(args.get("location") or ""),
                salary_text=str(args.get("salary_text") or ""),
                role_track=str(args.get("role_track") or ""),
            )
        if name == "propose_change":
            return self.engine.propose_change(
                str(args["job_id"]),
                kind=str(args["kind"]),
                event_key=str(args["event_key"]),
                title=str(args["title"]),
                before_text=str(args["before_text"]),
                proposed_text=str(args["proposed_text"]),
                source=str(args.get("source") or "mcp"),
            )
        if name == "clipboard_export":
            detail = self.engine.get_job_detail(str(args["job_id"]))
            return build_task_packet(
                schema=str(args.get("schema") or "job_match_v1"),
                job=detail["job"],
                jd_body=detail["jd"]["body"],
                profile_summary=str(args.get("profile_summary") or ""),
            )
        if name == "clipboard_parse":
            return parse_result_packet(
                str(args["raw_text"]),
                expected_job_id=args.get("expected_job_id"),
            )
        raise CoreError("method_not_found", f"未知工具：{name}", status_code=404)

    def handle_message(self, msg: dict[str, Any]) -> dict[str, Any] | None:
        """Process one JSON-RPC 2.0 request and return a response (or None for notifications)."""
        req_id = msg.get("id")
        method = str(msg.get("method") or "")
        params = msg.get("params") or {}

        # Notifications have no id and expect no reply.
        if req_id is None and method.startswith("notifications/"):
            return None

        if method == "initialize":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": PROTOCOL_VERSION,
                    "capabilities": {"tools": {"listChanged": True}},
                    "serverInfo": {"name": "offer-pilot", "version": __version__},
                },
            }
        if method == "ping":
            return {"jsonrpc": "2.0", "id": req_id, "result": {}}
        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": self._visible_tools()}}
        if method == "tools/call":
            tool_name = str(params.get("name") or "")
            tool_args = params.get("arguments") or {}
            try:
                payload = self._call_tool(tool_name, tool_args)
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}],
                        "isError": False,
                    },
                }
            except CoreError as exc:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": json.dumps(exc.to_dict(), ensure_ascii=False)}],
                        "isError": True,
                    },
                }
            except Exception as exc:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [
                            {
                                "type": "text",
                                "text": json.dumps({"error": {"code": "internal_error", "message": str(exc)}}, ensure_ascii=False),
                            }
                        ],
                        "isError": True,
                    },
                }
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }

    def serve_stdio(self, stdin: TextIO | None = None, stdout: TextIO | None = None) -> int:
        inp = stdin or sys.stdin
        out = stdout or sys.stdout
        for raw_line in inp:
            line = raw_line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except ValueError as exc:
                resp = {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32700, "message": f"Parse error: {exc}"},
                }
                out.write(json.dumps(resp, ensure_ascii=False) + "\n")
                out.flush()
                continue
            resp = self.handle_message(msg)
            if resp is not None:
                out.write(json.dumps(resp, ensure_ascii=False) + "\n")
                out.flush()
        return 0
