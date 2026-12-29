"""100% synthetic demo workspace builder for OfferPilot.

Creates 36 completely fictional jobs covering all 7 main states, all 4 JD states
(missing / partial / ready / conflict), high-risk change confirmation proposals,
derived & manual todos, synthetic resume placeholders, and pending sync events.
Zero personal data, zero real companies.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from core.config import init_workspace
from core.engine import OfferPilotEngine

DEMO_COMPANIES: tuple[tuple[str, str, str, str], ...] = (
    ("示例云科", "北京·海淀", "AI / Agent 应用工程", "30K-45K"),
    ("星图数联", "上海·浦东张江", "后端研发", "28K-40K"),
    ("青禾智造", "深圳·南山科技园", "B 端 / 企业级产品", "25K-38K"),
    ("云舟创新", "杭州·余杭未来科技城", "全栈研发", "26K-36K"),
    ("光年算力示例", "北京·朝阳望京", "AI / Agent 应用工程", "35K-50K"),
    ("清流软件示例", "成都·高新区", "前端研发", "20K-30K"),
    ("方舟数科示例", "上海·徐汇", "数据 / 算法工程", "30K-42K"),
    ("启航人力外包示例", "深圳·福田", "后端研发", "18K-35K"),
    ("远景协创示例", "远程 / 混合办公", "AI / Agent 应用工程", "28K-40K"),
    ("明镜智控示例", "杭州·滨江", "测试 / 效能与运维", "22K-32K"),
    ("晨曦企业服务示例", "广州·天河", "B 端 / 企业级产品", "24K-34K"),
    ("汇通咨询代招示例", "北京·亦庄", "项目交付 / 客户成功", "20K-40K"),
)

DEMO_TITLES: tuple[str, ...] = (
    "AI 工作流应用工程师",
    "高级后端研发工程师（Python/Go）",
    "供应链计划与协同产品经理",
    "全栈架构工程师",
    "大模型落地交付工程师（FDE）",
    "中台前端技术专家",
    "数据平台研发工程师",
    "企业级系统研发工程师（驻场项目）",
    "远程 Agent 平台开发工程师",
    "质量效能与自动化工程师",
    "B 端流程引擎产品经理",
    "数字化交付顾问（代招）",
)

READY_JD_TEMPLATE = (
    "岗位职责：\n"
    "1. 负责 {company} {title} 核心模块的架构设计、需求拆解与高质量交付。\n"
    "2. 协同产品、研发与业务团队建立可量化指标看板，持续优化系统稳定性与协作效率。\n"
    "3. 沉淀可复用的自动化工具与技术规范，推动团队工程体验提升。\n"
    "任职要求：\n"
    "1. 3年以上相关研发或B端产品落地经验，具备清晰的结构化拆解与跨团队沟通能力。\n"
    "2. 熟悉 SQL、接口契约设计、状态机建模或 AI Agent 工具编排实践。\n"
    "3. 注重事实依据与结果闭环，具备良好的工程规范意识。"
)

CONFLICT_JD_TEMPLATE = (
    "岗位职责：\n"
    "1. 负责 {company} 新一季 {title} 国际业务线中台扩展与多区域版本交付。\n"
    "2. 统筹核心接口治理、性能优化与跨区域团队技术协同。\n"
    "任职要求：\n"
    "1. 5年以上中大型平台设计经验，具备优秀的复杂系统拆解能力。\n"
    "2. 熟悉高可靠本地持久化、自动化测试门禁或跨端协作工具研发。"
)


def seed_demo_workspace(workspace: str | Path, *, reset_config: bool = False) -> dict[str, Any]:
    """Populate a clean synthetic demo workspace with 36 jobs and rich states."""
    ws = Path(workspace).expanduser().resolve()
    init_workspace(ws, preset="general_tech", force_config=reset_config)
    engine = OfferPilotEngine(ws)

    # 1. Synthetic profile & resume placeholders (100% fictional)
    (ws / "profile" / "candidate_profile.json").write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "profile_status": "confirmed",
                "candidate_alias": "示例候选人",
                "summary": "5 年企业级系统与 AI 工作流落地经验（全部演示条目均为虚构合成数据）",
                "facts": [
                    {
                        "fact_id": "F-DEMO-001",
                        "category": "project_outcome",
                        "claim": "在虚构示例公司主导订单与审批中台重构，建立清晰状态机与自动化校验流水线",
                        "evidence_level": "E2",
                        "evidence_ref": "<PERSONAL_KB>/demo/project-alpha-review.md#L10-L35",
                        "status": "confirmed",
                        "resume_usable": "yes",
                    },
                    {
                        "fact_id": "F-DEMO-002",
                        "category": "project_outcome",
                        "claim": "搭建本地优先多代理协作工具链，将人工筛选与复盘准备耗时明显压缩",
                        "evidence_level": "E2",
                        "evidence_ref": "<PERSONAL_KB>/demo/agent-tooling-notes.md#L1-L28",
                        "status": "confirmed",
                        "resume_usable": "yes",
                    },
                ],
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    resumes_dir = ws / "resumes"
    resumes_dir.mkdir(parents=True, exist_ok=True)
    (resumes_dir / "master_resume_demo_v1.md").write_text(
        "# 示例候选人 · 可追溯母版简历（100% 合成演示）\n\n"
        "- 核心方向：企业级后端 / AI Agent 应用工程 / B 端系统产品\n"
        "- 事实引用：`F-DEMO-001`、`F-DEMO-002`（均达 E2 级一手证据）\n",
        encoding="utf-8",
    )
    (resumes_dir / "demo_cloud_ai_engineer_draft.md").write_text(
        "# 岗位定制草稿 · 示例云科 AI 工作流应用工程师（prepared，待本人核对提交）\n\n"
        "- 对应主岗说明：紧扣状态机治理与多代理工具编排能力，无编造数字。\n",
        encoding="utf-8",
    )
    (resumes_dir / "greeting_templates_demo.md").write_text(
        "# 打招呼草稿参考（由求职者核对后在原站手动发送）\n\n"
        "> 您好，看到贵司该岗位聚焦复杂业务流程与 AI 工具落地，结合我过往企业级中台与状态机研发经验，期待进一步交流。\n",
        encoding="utf-8",
    )

    # 2. Generate 36 synthetic jobs covering all 7 states & 4 JD states
    channels = ("company_careers", "public_board", "referral", "csv_import", "manual", "markdown_import")
    created_ids: list[str] = []
    stats = {"total": 0, "states": {}, "jd_statuses": {}}

    for idx in range(36):
        comp, loc, track, salary = DEMO_COMPANIES[idx % len(DEMO_COMPANIES)]
        title_base = DEMO_TITLES[idx % len(DEMO_TITLES)]
        wave = idx // len(DEMO_COMPANIES) + 1
        title = title_base if wave == 1 else f"{title_base}（方向 {wave}）"
        channel = channels[idx % len(channels)]
        pid = f"DEMO-{idx + 1:03d}"
        url = f"https://jobs.example.test/positions/{idx + 1:03d}"

        up = engine.upsert_job(
            company=comp,
            title=title,
            source_url=url,
            channel=channel,
            platform_job_id=pid,
            location=loc,
            salary_text=salary,
            role_track=track,
            inbound_id=f"IN{100 + idx}" if idx < 8 else "",
            rank=(1 if idx < 6 else (2 if idx < 16 else 3)),
            notes="合成演示岗位，可自由点击体验筛选、抽屉、JD 编辑与剪贴板回环。",
        )
        job = up["job"]
        uid = job["id"]
        ver = job["version"]
        created_ids.append(uid)

        # JD state distribution:
        # 0..25 ready (with idx 2 & 5 entering conflict), 26..30 partial, 31..35 missing
        if idx <= 25:
            jd_text = READY_JD_TEMPLATE.format(company=comp, title=title)
            jd_res = engine.jd_put(uid, body=jd_text, revision=0, source="feed", source_ref=f"demo-feed:{idx}")
            if jd_res["revision"] > 0:
                ver += 1
            if idx in (2, 5):
                alt_text = CONFLICT_JD_TEMPLATE.format(company=comp, title=title)
                engine.jd_put(uid, body=alt_text, revision=jd_res["revision"], source="mail", source_ref=f"demo-mail:{idx}")
        elif idx <= 30:
            jd_res = engine.jd_put(uid, body=f"负责 {title} 核心需求推进，详情待补齐...", revision=0, source="feed")
            if jd_res["revision"] > 0:
                ver += 1

        # Refresh exact version before state transitions
        ver = engine.get_job_detail(uid)["job"]["version"]

        # Risk & match summaries
        is_agency = ("外包" in comp) or ("代招" in comp)
        match_msg = (
            "核心经历与中台状态机 / AI 工具编排高度契合"
            if not is_agency
            else "基础技能有交集，但发布主体疑似外包/代招"
        )
        risk_msg = (
            "疑似人力外包或咨询代招，建议先核实雇主编制"
            if is_agency
            else ("薪资宽幅略大，首轮可确认定级与预算" if idx % 5 == 0 else "暂无明显硬风险")
        )
        ver = engine.apply_progress(
            uid, op="set_match", version=ver, request_id=f"demo-match-{idx}",
            payload={"match": match_msg, "risk": risk_msg},
        )["version"]

        # Distribute across all 7 main states
        if idx == 0:
            ver = engine.apply_progress(uid, op="focus", version=ver, request_id=f"demo-f-{idx}")["version"]
            ver = engine.apply_progress(uid, op="offer", version=ver, request_id=f"demo-o-{idx}")["version"]
            engine.add_manual_todo(
                uid, kind="follow_up", title="对比 Offer 总包与汇报线后确认答复",
                due="2026-12-31T18:00:00+08:00", version=ver, request_id=f"demo-td-{idx}",
            )
        elif idx in (1, 2, 3):
            ver = engine.apply_progress(uid, op="focus", version=ver, request_id=f"demo-f-{idx}")["version"]
            ver = engine.apply_progress(
                uid, op="interview", version=ver, request_id=f"demo-iv-{idx}",
                payload={
                    "start": f"2026-12-30T{10 + idx * 2:02d}:00:00+08:00",
                    "mode": "线上面试" if idx != 2 else "现场复试",
                    "next_step": "准备系统设计案例与追问复盘",
                },
            )["version"]
            if idx == 1:
                engine.propose_change(
                    uid,
                    kind="change_time",
                    event_key=f"demo:{uid}:reschedule:1",
                    title="确认一面改期提议（自动邮件线索）",
                    before_text="2026-12-30 12:00（线上）",
                    proposed_text="2026-12-31 15:00（线上）",
                    before_value={"start": "2026-12-30T12:00:00+08:00"},
                    proposed_value={"start": "2026-12-31T15:00:00+08:00"},
                    source="mail",
                    source_ref="demo-mail:reschedule-1",
                )
            if idx == 3:
                engine.propose_change(
                    uid,
                    kind="cancel_interview",
                    event_key=f"demo:{uid}:cancel:1",
                    title="确认原定面试取消提议（需本人核实）",
                    before_text="2026-12-30 16:00（线上）",
                    proposed_text="招聘方提议暂缓本轮并另约时间",
                    before_value={"interview_active": True},
                    proposed_value={"interview_active": False},
                    source="mail",
                    source_ref="demo-mail:cancel-1",
                )
        elif idx in (4, 5, 6, 7):
            ver = engine.apply_progress(uid, op="focus", version=ver, request_id=f"demo-f-{idx}")["version"]
            ver = engine.apply_progress(
                uid, op="sent", version=ver, request_id=f"demo-s-{idx}",
                payload={"resume_status": "sent_known" if idx % 2 == 0 else "sent_unknown"},
            )["version"]
            if idx == 4:
                engine.emit_derived_todo(
                    uid, kind="reply", event_key=f"demo:{uid}:reply:1",
                    title="回复招聘方关于到岗时间与项目细节的询问", priority="normal", target="original",
                )
        elif idx in (8, 9, 10, 11):
            ver = engine.apply_progress(uid, op="focus", version=ver, request_id=f"demo-f-{idx}")["version"]
            ver = engine.apply_progress(
                uid, op="set_resume", version=ver, request_id=f"demo-r-{idx}",
                payload={"resume_status": "ready" if idx % 2 == 0 else "preparing"},
            )["version"]
            if idx == 8:
                engine.add_manual_todo(
                    uid, kind="send_resume", title="核对定制草稿后在原站手动提交",
                    version=ver, request_id=f"demo-td-{idx}",
                )
        elif idx in (12, 13, 14, 15):
            engine.apply_progress(uid, op="contact", version=ver, request_id=f"demo-c-{idx}")
        elif idx >= 30:
            reason = "疑似外包/代招跳过" if is_agency else "暂不符合当前目标方向"
            engine.apply_progress(uid, op="skip", version=ver, request_id=f"demo-sk-{idx}", payload={"reason": reason})
        elif idx in (16, 17):
            engine.emit_derived_todo(
                uid, kind="decide", event_key=f"demo:{uid}:decide:1",
                title="审阅完整 JD 并决定是否推进", target="detail",
            )

    # Acknowledge earlier seed sync noise, leaving the latest 3 sync events pending for demo preview
    pulled = engine.sync_pull(limit=200)
    events = pulled["events"]
    if len(events) > 3:
        engine.sync_ack(events[-4]["seq"])

    board = engine.list_board()
    for j in board["jobs"]:
        stats["total"] += 1
        stats["states"][j["state"]] = stats["states"].get(j["state"], 0) + 1
        stats["jd_statuses"][j["jd_status"]] = stats["jd_statuses"].get(j["jd_status"], 0) + 1

    return {
        "workspace": str(ws),
        "job_count": stats["total"],
        "states": stats["states"],
        "jd_statuses": stats["jd_statuses"],
        "open_todos": len(board["todos"]),
        "sync_pending_count": board["sync_pending_count"],
    }
