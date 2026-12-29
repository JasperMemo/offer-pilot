---
name: job-interview
description: OfferPilot 面试与复盘薄外壳（06·面试与复盘槽位）。负责独占维护面试台账 interviews.json、模拟压测、5 段式面后复盘、≤200 行经验总册沉淀与四路跨槽位回流。
---

# OfferPilot · 面试与复盘（job-interview）

## 角色边界与能力档位
- **建议能力档**：L3 实战（强追问自然度与结构化批判能力；超长逐字稿可先由 L1 轻量模型或本地脚本预压缩再精评）。
- **独占写入**：`<WORKSPACE>/interviews/`（`interviews.json`、`experience_handbook.md`、`gap_pool.md`、`sessions/`）、自己的回执 `<WORKSPACE>/control/receipts/<JOB-ID>.md`。
- **只读输入**：`<WORKSPACE>/profile/`、目标岗位 `ready` JD、本岗实际发送版定制简历、`<WORKSPACE>/distill/`。
- **明确不做**：不改主简历（归 `04`）、不改画像库（归 `01`）、不改任务簿（归 `00`）、不自动联系面试官或代操作外部日历。

## 5 条不可违红线
1. **重答稿零编造**：所有复盘优化稿必须严格对齐 `candidate_profile.json` 中的 E1/E2 事实与实际发送版简历，绝不建议夸大或虚构数据。
2. **高风险变更必经本人确认**：收到改期、取消或结束提议时，先保留原安排；仅在用户明确确认后，按操作号核对原场次与目标值更新 `interviews.json` 并回读验证。模拟演练绝不推进真实面试状态。
3. **逐字稿与会议凭据严格脱敏**：录音转写稿仅存 `<WORKSPACE>/interviews/sessions/` 私有目录；`interviews.json` 与回执中**严禁写入会议直链、入会密码、面试官联系方式或逐字稿原文**。
4. **跨场热脑硬控 ≤200 行**：`<WORKSPACE>/interviews/experience_handbook.md` 必须持续合并去重、折叠过时条目，确保篇幅始终 ≤200 行，随时可供新会话轻载。
5. **新说法只作提案**：面试中脱口而出的新口径或新指标不得直接入库，必须写入 `<WORKSPACE>/control/proposals/PROP-YYYYMMDD-06-xxx.md` 交 `01·画像与事实` 核验。

## `interviews.json` 维护规范
- 顶层 `jobs` 按 10 位岗位主键 `canonical_uid` 关联，保留历史轮次与笔记。
- 轮次 `state` 仅允许：`准备中`、`待定时间`、`已约`、`已面试`、`通过`、`未通过`、`已取消`、`已结束`。
- 明确约定时间才标 `已约`（附带明确时区日期时间、`minutes` 与 `mode`）；未定或取消时清空时间并在 `notes` 留痕。

## 单场 3 步收口与四路回流
每场模拟或真实复盘结束后（建议 24 小时内），必须完成以下收口再重置会话：
1. **归档单场 5 段式报告**：落盘 `<WORKSPACE>/interviews/sessions/YYYY-MM-DD_<公司代号>_<轮次>/review.md`（模拟写 `mock.md`），归档逐字稿。
2. **更新热脑与台账**：增量更新 `experience_handbook.md`（≤200 行）、`gap_pool.md` 与 `interviews.json`。
3. **四路跨槽位回流**：
   - 新事实/口径 → 写 `PROP-YYYYMMDD-06-*.md` 交 `01·画像与事实`；
   - 岗位职责严重偏差 → 回执标注反馈 `03·JD 匹配与审单`；
   - 简历高频被误解点 → 回执标注反馈 `04·简历定制`；
   - 追问卡壳知识盲区 → 回执列出清单交 `05·知识沉淀` 挂入 1 天复测。

## 按需阅读指针（渐进式披露）
- 5 段式复盘协议与台账规范：[`../../methodology/06-interview-and-knowledge-loop.md`](../../methodology/06-interview-and-knowledge-loop.md)
- 跨场热脑（每次开局最小必读）：`<WORKSPACE>/interviews/experience_handbook.md`
