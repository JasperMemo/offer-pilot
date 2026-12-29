# OfferPilot 通用求职方法论体系（Methodology）

> 本目录沉淀了一套在真实求职实战中提炼出的**本地优先、人在回路、证据可追溯**求职方法论。
> 无论你是使用多 AI 代理协作（Gemini / Claude / Codex / OpenCode），还是单人手动整理求职材料，都可以直接按这套规范运转。

## 为什么需要一套「方法论」而不是零散提示词？

在用 AI 辅助求职时，最常见的四个失控点是：
1. **简历失真**：AI 为了迎合 JD 悄悄拔高数字、拼凑不存在的经历，面试一追问即露馅。
2. **上下文爆炸与状态打架**：所有岗位、简历、面经堆在同一个长对话里，越聊越忘、互相覆盖结论。
3. **低质噪音吞噬精力**：未经去重与初筛的岗位列表直接灌进大模型，既浪费额度又难以识别代招与虚标。
4. **越界与失控**：缺乏人工闸门与状态机防护，导致误投递、误覆盖已确认面试时间或泄露个人隐私。

OfferPilot 用 6 份精简规范文档解决以上问题，并将具体操作拆解到 [`../skills/`](../skills/README.md) 中的 7 套正交薄 Skill。

## 阅读地图

| 顺序 | 文档 | 解决的核心问题 | 关联 Skill |
| :---: | :--- | :--- | :--- |
| 01 | [证据分级与事实核验规则](01-evidence-grading.md) | 用 E1–E4 四级证据杜绝简历编造，建立画像解冻标准与敏感原件边界 | `job-profile`、`job-resume` |
| 02 | [单一事实真源与状态机防护](02-single-source-and-state-machine.md) | 统一工作区配置、岗位主键、JD 四态、主状态机、防复活待办与本地同步队列 | `job-board`、`core/` |
| 03 | [岗位评估框架与风险识别清单](03-job-evaluation-and-risk-signals.md) | 先压后读降耗、四维评估模型、外包/代招/虚标识别与每日人工审核闸门 | `job-collect`、`job-match` |
| 04 | [人在回路、平台合规与隐私红线](04-human-in-the-loop-and-compliance.md) | 投递与沟通人工红线、风控熔断、链接规范化与个人数据物理隔离 | 全部 Skill |
| 05 | [多代理协作与长会话收口协议](05-multi-agent-workflow.md) | 薄 Skill 渐进披露、7 角色拓扑、L1–L4 能力路由、回执验收与热交接/收口 | `job-board`、全部 Skill |
| 06 | [知识蒸馏、脱稿复述与面试复盘闭环](06-interview-and-knowledge-loop.md) | 领域资料只读缓存转换、间隔复习、5 段式面后复盘与跨槽位回流机制 | `job-distill`、`job-interview` |
| 07 | [求职管家、自动上下文治理与跨 Harness 接入契约](07-harness-and-context-governance.md) | 单入口管家骨架（`SOUL.md`+`AGENTS.md`）、自动沉淀收口、MCP/CLI/API 三通道嵌套与安全护栏 | `pilot-steward`、`integrations/` |

## 10 分钟快速起步

如果你刚克隆本仓库，想在引入本地看板之前先用纯文档 + 自己现有的 AI Agent 跑起第一轮求职流程：

1. **建立外部工作区**：在本仓库之外新建个人工作目录（下文统一记作 `<WORKSPACE>`），严禁将个人资料放入本开源代码仓。
2. **一键接入你的本地 Agent**：查看 [`../integrations/README.md`](../integrations/README.md)，选择「求职管家单入口」安装引导词或对应 Harness 模板，交给你的 Agent 自动挂载 `SOUL.md`、`AGENTS.md` 与 `skills/`。
3. **先立事实底盘**：阅读 [01-evidence-grading.md](01-evidence-grading.md)，搭配 [`job-profile`](../skills/job-profile/SKILL.md) 整理个人经历台账与求职目标。
4. **再跑线索与审核**：阅读 [03-job-evaluation-and-risk-signals.md](03-job-evaluation-and-risk-signals.md)，用 [`job-collect`](../skills/job-collect/SKILL.md) 与 [`job-match`](../skills/job-match/SKILL.md) 完成去重、初筛与人工 `apply / skip / later` 审核（无工具时自动降级为纯文本独立流程）。
5. **按需激活定制与复盘**：仅对本人拍板 `apply` 的岗位，调用 [`job-resume`](../skills/job-resume/SKILL.md) 产出可追溯定制草稿；进入面试后启用 [`job-interview`](../skills/job-interview/SKILL.md) 与 [`job-distill`](../skills/job-distill/SKILL.md) 形成复盘回流。
