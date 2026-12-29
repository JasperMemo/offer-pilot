"""Unit tests for OfferPilotEngine: aliases, JD 4-state, 7-state machine,
non-resurrection todos, 3-state high-risk proposals, and local sync queue.
"""
from __future__ import annotations

import os
from pathlib import Path
import tempfile
import unittest

from core.config import ENV_MONITOR_ONLY, init_workspace
from core.engine import OfferPilotEngine
from core.models import CoreError

SAMPLE_READY_JD = (
    "岗位职责：\n"
    "1. 负责核心订单与库存平台的需求分析、领域建模与系统落地推进。\n"
    "2. 协同研发与数据团队建立关键指标看板，持续优化系统稳定性与交付效率。\n"
    "任职要求：\n"
    "1. 3年以上相关研发或B端产品经验，具备良好的结构化拆解与跨团队沟通能力。\n"
    "2. 熟悉 SQL、接口契约设计及复杂业务状态机治理。"
)

SAMPLE_ALT_READY_JD = (
    "岗位职责：\n"
    "1. 负责海外供应链履约中台架构规划与多区域结算系统设计。\n"
    "2. 主导跨部门重点版本迭代，保障高并发链路可用性。\n"
    "任职要求：\n"
    "1. 5年以上中台系统经验，具备清晰的成本意识与复杂项目推动力。\n"
    "2. 有国际化业务或自动化测试基建经验优先。"
)


class EngineCoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.ws = Path(self._tmp.name) / "ws"
        init_workspace(self.ws)
        self.engine = OfferPilotEngine(self.ws)

    def tearDown(self) -> None:
        os.environ.pop(ENV_MONITOR_ONLY, None)
        self._tmp.cleanup()

    def test_no_fuzzy_merge_and_alias_protections(self) -> None:
        # Same company + same title with different URLs MUST stay two distinct jobs
        j1 = self.engine.upsert_job(
            company="示例科技",
            title="AI 应用工程师",
            source_url="https://jobs.example.test/job/101",
            channel="public_board",
            platform_job_id="P101",
            inbound_id="IN101",
        )["job"]
        j2 = self.engine.upsert_job(
            company="示例科技",
            title="AI 应用工程师",
            source_url="https://jobs.example.test/job/102",
            channel="public_board",
            platform_job_id="P102",
        )["job"]
        self.assertNotEqual(j1["id"], j2["id"])

        # Same URL backfills missing salary without creating a third job
        r3 = self.engine.upsert_job(
            company="示例科技",
            title="AI 应用工程师",
            source_url="https://jobs.example.test/job/101?utm_source=demo",
            salary_text="25K-35K",
        )
        self.assertFalse(r3["created"])
        self.assertEqual(r3["job"]["id"], j1["id"])
        self.assertEqual(r3["job"]["salary_text"], "25K-35K")

        # Alias resolves transparently & refuses silent rebinding
        self.assertEqual(self.engine.get_job_detail("IN101")["job"]["id"], j1["id"])
        with self.assertRaises(CoreError) as ctx:
            self.engine.add_alias("IN101", j2["id"], source="manual")
        self.assertEqual(ctx.exception.code, "conflict")

    def test_jd_four_state_lifecycle_and_conflict_guard(self) -> None:
        job = self.engine.upsert_job(company="示例云", title="平台工程师", inbound_id="IN201")["job"]
        uid = job["id"]

        # 1. Initially missing
        jd0 = self.engine.jd_get("IN201")
        self.assertEqual(jd0["status"], "missing")
        self.assertEqual(jd0["revision"], 0)

        # 2. Short text -> partial
        jd1 = self.engine.jd_put("IN201", body="负责后台服务开发...", revision=0, source="feed")
        self.assertEqual(jd1["status"], "partial")
        self.assertEqual(jd1["revision"], 1)

        # 3. Auto backfill partial -> ready
        jd2 = self.engine.jd_put(uid, body=SAMPLE_READY_JD, revision=1, source="feed", source_ref="feed:1")
        self.assertEqual(jd2["status"], "ready")
        self.assertEqual(jd2["revision"], 2)

        # 4. Same normalized text is strictly idempotent
        jd_same = self.engine.jd_put(uid, body=SAMPLE_READY_JD.replace("\n", "\r\n") + "\n", revision=2, source="feed")
        self.assertEqual(jd_same["revision"], 2)
        self.assertEqual(jd_same["status"], "ready")

        # 5. Differing full JD from feed -> enters conflict, preserves original body!
        jd3 = self.engine.jd_put(uid, body=SAMPLE_ALT_READY_JD, revision=2, source="feed", source_ref="feed:2")
        self.assertEqual(jd3["status"], "conflict")
        self.assertEqual(jd3["body"], jd2["body"])
        self.assertIsNotNone(jd3["conflict"])
        self.assertEqual(jd3["conflict"]["source_ref"], "feed:2")

        # 6. Non-user replace=True is forbidden
        with self.assertRaises(CoreError) as ctx:
            self.engine.jd_put(uid, body=SAMPLE_ALT_READY_JD, revision=3, source="feed", replace=True)
        self.assertEqual(ctx.exception.code, "forbidden_replace")

        # 7. Stale revision fails with version_conflict
        with self.assertRaises(CoreError) as ctx2:
            self.engine.jd_put(uid, body=SAMPLE_ALT_READY_JD, revision=1, source="user", replace=True)
        self.assertEqual(ctx2.exception.code, "version_conflict")

        # 8. User explicit replace resolves conflict cleanly
        jd4 = self.engine.jd_put(uid, body=SAMPLE_ALT_READY_JD, revision=3, source="user", replace=True)
        self.assertEqual(jd4["status"], "ready")
        self.assertIsNone(jd4["conflict"])
        self.assertIn("海外供应链", jd4["body"])

    def test_main_state_machine_idempotency_and_skip_restore(self) -> None:
        job = self.engine.upsert_job(company="示例数科", title="产品经理")["job"]
        uid = job["id"]
        self.assertEqual(job["state"], "待决定")
        self.assertTrue(job["discover"])

        r1 = self.engine.apply_progress(uid, op="contact", version=1, request_id="req-1")
        self.assertEqual(r1["job"]["state"], "沟通中")
        # Replaying same request_id + payload returns cached result idempotently
        r1_dup = self.engine.apply_progress(uid, op="contact", version=1, request_id="req-1")
        self.assertEqual(r1_dup["version"], r1["version"])
        # Same request_id with different payload raises request_conflict
        with self.assertRaises(CoreError) as ctx:
            self.engine.apply_progress(uid, op="focus", version=1, request_id="req-1")
        self.assertEqual(ctx.exception.code, "request_conflict")

        r2 = self.engine.apply_progress(uid, op="set_resume", version=2, payload={"resume_status": "ready"})
        self.assertEqual(r2["job"]["state"], "准备简历")
        r3 = self.engine.apply_progress(uid, op="sent", version=3)
        self.assertEqual(r3["job"]["state"], "已发简历")
        r4 = self.engine.apply_progress(uid, op="interview", version=4, payload={"start": "2026-12-30T15:00:00+08:00"})
        self.assertEqual(r4["job"]["state"], "面试中")
        r5 = self.engine.apply_progress(uid, op="offer", version=5)
        self.assertEqual(r5["job"]["state"], "Offer与谈薪")

        # Skip archives job; restore recovers active status cleanly
        r6 = self.engine.apply_progress(uid, op="skip", version=6, payload={"reason": "方向微调"})
        self.assertEqual(r6["job"]["state"], "已结束")
        r7 = self.engine.apply_progress(uid, op="restore", version=7)
        self.assertEqual(r7["job"]["state"], "Offer与谈薪")

    def test_derived_todo_non_resurrection(self) -> None:
        job = self.engine.upsert_job(company="示例网络", title="全栈工程师")["job"]
        uid = job["id"]
        ev1 = self.engine.emit_derived_todo(
            uid, kind="reply", event_key=f"{uid}:reply:msg-001", title="回复招聘方首条消息"
        )
        self.assertTrue(ev1["created"])
        todo_id = ev1["todo_id"]

        # Resolve as ignore
        self.engine.resolve_todo(uid, todo_id=todo_id, decision="ignore", version=1, request_id="ign-1")

        # Re-emitting same event_key MUST be suppressed (no resurrection)
        ev1_again = self.engine.emit_derived_todo(
            uid, kind="reply", event_key=f"{uid}:reply:msg-001", title="回复招聘方首条消息"
        )
        self.assertFalse(ev1_again["created"])
        self.assertTrue(ev1_again["suppressed"])

        # A genuinely new message event creates a new todo
        ev2 = self.engine.emit_derived_todo(
            uid, kind="reply", event_key=f"{uid}:reply:msg-002", title="回复招聘方第二条消息"
        )
        self.assertTrue(ev2["created"])

    def test_high_risk_three_state_confirmation_and_sync_queue(self) -> None:
        job = self.engine.upsert_job(company="示例智能", title="架构师")["job"]
        uid = job["id"]
        self.engine.apply_progress(
            uid, op="interview", version=1, payload={"start": "2026-12-30T14:00:00+08:00"}
        )

        # Auto source proposes reschedule -> original time MUST remain untouched
        prop = self.engine.propose_change(
            uid,
            kind="change_time",
            event_key=f"{uid}:reschedule:r1:v1",
            title="确认面试改期",
            before_text="2026-12-30 14:00",
            proposed_text="2026-12-31 10:00",
            before_value={"start": "2026-12-30T14:00:00+08:00"},
            proposed_value={"start": "2026-12-31T10:00:00+08:00"},
            source="mail",
        )
        self.assertTrue(prop["created"])
        detail_before = self.engine.get_job_detail(uid)
        self.assertEqual(detail_before["job"]["start"], "2026-12-30T14:00:00+08:00")

        # User accepts -> enters pending_apply (still showing old start until finalized)
        accepted = self.engine.resolve_todo(
            uid, todo_id=prop["proposal_id"], decision="accept", version=2, request_id="acc-1"
        )
        p_todo = [t for t in accepted["todos"] if t["todo_id"] == prop["proposal_id"]][0]
        self.assertEqual(p_todo["apply_state"], "pending_apply")
        self.assertEqual(p_todo["choices"], [])
        op_id = p_todo["operation_id"]

        # Stale/wrong operation_id is rejected
        with self.assertRaises(CoreError) as ctx:
            self.engine.finalize_proposal(prop["proposal_id"], operation_id="op_stale", ok=True)
        self.assertEqual(ctx.exception.code, "conflict")

        # Failure -> apply_failed -> retry -> finalize ok -> switches start atomically
        failed = self.engine.finalize_proposal(prop["proposal_id"], operation_id=op_id, ok=False, detail="timeout")
        self.assertEqual(failed["apply_state"], "apply_failed")
        retried = self.engine.resolve_todo(
            uid, todo_id=prop["proposal_id"], decision="retry", version=3, request_id="ret-1"
        )
        self.assertEqual(retried["todos"][0]["apply_state"], "pending_apply")
        done = self.engine.finalize_proposal(prop["proposal_id"], operation_id=op_id, ok=True)
        self.assertEqual(done["apply_state"], "applied")

        detail_after = self.engine.get_job_detail(uid)
        self.assertEqual(detail_after["job"]["start"], "2026-12-31T10:00:00+08:00")
        self.assertEqual(detail_after["todos"], [])

        # Local sync queue pull & idempotent ack
        pulled = self.engine.sync_pull(limit=50)
        self.assertGreaterEqual(pulled["count"], 2)
        next_cur = pulled["next_cursor"]
        ack1 = self.engine.sync_ack(next_cur)
        self.assertFalse(ack1["idempotent"])
        ack2 = self.engine.sync_ack(next_cur)
        self.assertTrue(ack2["idempotent"])
        self.assertEqual(self.engine.sync_pull()["count"], 0)

        # Monitor-only mode blocks mutations while allowing reads
        os.environ[ENV_MONITOR_ONLY] = "1"
        self.assertEqual(self.engine.sync_pull()["count"], 0)
        with self.assertRaises(CoreError) as ctx_ro:
            self.engine.apply_progress(uid, op="focus", version=detail_after["job"]["version"])
        self.assertEqual(ctx_ro.exception.code, "monitor_only_blocked")


if __name__ == "__main__":
    unittest.main()
