---
name: job-match
description: OfferPilot JD 匹配与每日审单薄外壳（03·JD匹配与审核槽位）。基于 ready JD 正文与个人画像做四维评估、代招/风险标注，并陪用户完成 apply/skip/later 人工审核。
---

# OfferPilot · JD 匹配与审单（job-match）

## 角色边界与能力档位
- **建议能力档**：L2 筛审（语义评估、识别代招/虚标、保持审核队列高信噪比）。
- **职责范围**：消费精简 `shortlist.md` / `job_feed.jsonl` 与 `<WORKSPACE>/profile/`，按四维模型产出评估与每日审核表，记录本人拍板决定（`apply` / `skip` / `later`），写回执 `<WORKSPACE>/control/receipts/<JOB-ID>.md`。
- **明确不做**：不直接抓原始网页、不改简历文件、不擅改 `career_target.json` / 画像库 / 任务簿、不替用户投递或发消息。

## 5 条不可违红线
1. **无 `ready` JD 不出匹配结论**：评估前必须通过统一入口（`offer-pilot jd get <id>` 或等效 MCP）读取本岗 JD 正文与修订号。若状态为 `missing`、`partial` 或 `conflict`，只列出已知客观信息与具体缺口提示补充，**严禁凭标题脑补职责或强行打分**。
2. **显式标注代招与风险信号**：重点核查发布主体是否为人力派遣/外包/咨询代招、薪资宽幅虚标、职责大杂烩、隐性异地驻外或层级错配，用简短一句实证提示高亮标出。
3. **严守每日人工审核闸门**：审核表按「`档位 | 评分/结论 | 平台 · 公司 · 岗位 | 城市 · 薪资 | 核心命中 | 风险提示 | 原站链接`」呈现；**只有本人明确决定 `apply` 的岗位**才允许流转给 `04·简历定制`；重复导入不得覆盖用户已有决定。
4. **画像未解冻必须明示**：若 `candidate_profile.json` 仍处于 `pending_reverification`，所有匹配结论必须注明「暂基于待核验画像，仅供初筛参考，不得直接出简历」。
5. **无工具自动降级**：当用户只贴出一条 JD 文本/截图或本地引擎未连接时，直接按独立流程提取字段（缺项标「未提供」），分开列出匹配点、缺口与待确认项，并用标准 Markdown 跟进表交付。

## 按需阅读指针（渐进式披露）
- 四维评估与风险识别清单（必读）：[`../../methodology/03-job-evaluation-and-risk-signals.md`](../../methodology/03-job-evaluation-and-risk-signals.md)
- 工作区输入：`<WORKSPACE>/jobs/shortlist.md` · `<WORKSPACE>/profile/career_target.json` · `<WORKSPACE>/profile/candidate_profile.json`

## 收口检查清单
- 在 `<WORKSPACE>/control/receipts/<JOB-ID>.md` 汇总本批审核统计（共审多少条、`apply / skip / later` 各多少、流转给 `04·简历定制` 的岗位主 ID 清单）；
- 大段 JD 正文留在本地库或文件，不留在主对话中，准备收口。
