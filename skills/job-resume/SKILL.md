---
name: job-resume
description: OfferPilot 简历定制薄外壳（04·简历定制槽位）。基于已解冻确认的画像产出可追溯简历母版、独立岗位版定制草稿与打招呼草稿，严禁编造数字或覆写主简历。
---

# OfferPilot · 简历定制（job-resume）

## 角色边界与能力档位
- **建议能力档**：L3 精磨（强结构化写作与事实约束遵守能力；终稿可做独立只读事实核验）。
- **独占写入**：`<WORKSPACE>/resumes/`（主简历母版、独立岗位定制包、打招呼草稿）、自己的回执 `<WORKSPACE>/control/receipts/<JOB-ID>.md`。
- **明确不做**：不采集岗位、不替用户投递或发送消息、不擅改 `candidate_profile.json`、不覆写主简历母版、不承担面试排班与复盘（归 `06·面试与复盘`）。

## 6 条不可违红线
1. **未解冻不出可投递简历**：开工前必须检查 `<WORKSPACE>/profile/candidate_profile.json` 的 `profile_status`。若仍为 `pending_reverification`，只允许搭建版式结构与缺口清单，**严禁生成可直接投递的成品版本**。
2. **每条事实与数字必可追溯**：所有经历、成果与量化数据必须源自 E1/E2 已确认事实并可映射到 `fact_id` / `evidence_ref`；严禁 AI 编造、拔高或补造数字；严格尊重 `resume_visibility: "excluded"` 字段设置。
3. **先核对 `ready` JD 再定制**：定制前通过统一入口读取本岗 `ready` JD 正文与修订号，仅围绕真实岗位要求调整呈现顺序与已证实侧重点。
4. **独立版本，绝不覆写母版**：每个目标岗位生成独立目录/文件（如 `<WORKSPACE>/resumes/<canonical_uid>_<公司代号>_<岗位>/`），保留可追溯注释版与面向阅读的投递草稿版。
5. **区分「已准备待提交（`prepared`）」与「本人实际发送版」**：生成草稿并在本地建档仅表示 `prepared`，绝不标记为已投递；仅凭发送事实无法确定具体文件版本时，标为「已发，版本待核」，禁止把所有历史文件都标为已发。
6. **新表述只提提案，不直改画像**：定制或沟通中浮现的新事实/新数字，必须写入 `<WORKSPACE>/control/proposals/PROP-YYYYMMDD-04-xxx.md` 交 `01·画像与事实` 核验。

## 按需阅读指针（渐进式披露）
- E1–E4 证据分级规范：[`../../methodology/01-evidence-grading.md`](../../methodology/01-evidence-grading.md)
- 事实提案模板：[`../_templates/proposal.template.md`](../_templates/proposal.template.md)
- 工作区画像与简历目录：`<WORKSPACE>/profile/candidate_profile.json` · `<WORKSPACE>/resumes/`

## 收口检查清单
- 自检所有量化数字均已对齐 E1/E2 事实且无敏感隐私冗余；
- 交付「独立定制简历路径 + 打招呼草稿 + 原站直达链接」，由用户本人在原站核对提交；
- 写回执 `<WORKSPACE>/control/receipts/<JOB-ID>.md` 并收口。
