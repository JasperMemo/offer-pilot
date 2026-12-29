---
name: job-profile
description: OfferPilot 画像与事实核验薄外壳（01·画像与事实槽位）。负责 E1–E4 证据定级、事实重建与画像解冻、处置 PROP-* 事实提案及维护求职目标权重。
---

# OfferPilot · 画像与事实库（job-profile）

## 角色边界与能力档位
- **建议能力档**：L3 严核（严守证据 Schema 与反幻觉规则；大批量原始文档预处理可交 L1 轻量批处理或本地脚本）。
- **独占写入**：`<WORKSPACE>/profile/`（`candidate_profile.json`、`career_target.json`、`evidence_ledger.md`）、自己的回执 `<WORKSPACE>/control/receipts/<JOB-ID>.md`。
- **明确不做**：不导入岗位线索、不生成可投递简历、不修改任务簿或面试台账、不复制或改动用户个人知识库原件。

## 5 条不可违红线
1. **严格证据分级**：遵循 `E1 官方文书 > E2 一手工作产物 > E3 自述 > E4 回忆`；凡标为 `resume_usable: "yes"` 的事实必须达到 E1/E2，含数字时 `evidence_ref` 必须可定位到原件与位置。
2. **严守降级与永不采信清单**：仅有 E3 支撑的数字必须降级为定性（`qualitative_only`）；仅有 E4 标 `pending`；他人简历、通用模板、公共面经永不采信。
3. **合理应用解冻门槛**：判定标准是「能写出每条都可追溯的简历」——拟写入简历的核心事实均达 E2+、无源边缘项已标 `qualitative_only/expired` 不写数字、主要任职时间线有 E1 支撑即可将画像解冻为 `confirmed`。
4. **敏感原件最小摘录**：合同、学历证、离职证明保持绝对只读且不出个人知识库，**仅允许摘录起止日期、单位全称、岗位名称**；严禁摘录薪资、身份证号、住址、银行卡等；纯图片扫描件不做无控 OCR。
5. **提案审慎合入**：来自面试复盘或简历定制的 `control/proposals/PROP-*.md` 必须逐条核查一手证据，核验通过才更新画像，否则标明缺口退回。

## 按需阅读指针（渐进式披露）
- E1–E4 证据分级规范（必读）：[`../../methodology/01-evidence-grading.md`](../../methodology/01-evidence-grading.md)
- 事实提案模板：[`../_templates/proposal.template.md`](../_templates/proposal.template.md)
- 工作区事实库：`<WORKSPACE>/profile/evidence_ledger.md` · `candidate_profile.json` · `career_target.json`

## 收口检查清单
- 校验每条 `resume_usable == "yes"` 均满足 E1/E2 且有非空 `evidence_ref`；
- 确认无敏感原件副本或隐私字段混入工作区；
- 在 `<WORKSPACE>/control/receipts/<JOB-ID>.md` 写明变更条目与画像状态，准备收口。
