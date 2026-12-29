# OfferPilot 跨代理薄 Skill 套件（Skills）

> 适配 Gemini / Claude / Codex / OpenCode / Cursor / DSH / Orca 等任意主流 Agent Harness。
> 采用**渐进式披露（薄外壳）**设计：每份 Skill 控制在轻量篇幅内，明确职责边界、唯一写权、硬红线与按需阅读指针，防止上下文膨胀与多写冲突。

## 两种使用方式（共享同一份 `<WORKSPACE>`）

### 方式 A：求职管家单入口（默认推荐，适合大多数求职者）
无需理解多 Agent 编排或手动管理 `/clear`。只需将 [`pilot-steward/`](pilot-steward/) 挂载到你的默认 AI 代理（见 [`../integrations/README.md`](../integrations/README.md)）：
- [`pilot-steward/SOUL.md`](pilot-steward/SOUL.md)：管家风格与「人的注意力优先」沟通准则
- [`pilot-steward/AGENTS.md`](pilot-steward/AGENTS.md)：红线、后台按领域派单与**自动上下文沉淀/收口规则**
- [`pilot-steward/MEMORY.template.md`](pilot-steward/MEMORY.template.md)：≤80 行极薄热记忆模板

你平时只需跟「求职管家」自然聊天；后台会按需调用下方 6 个领域 Skill 完成单次或批量任务，并在批次结束后自动落盘沉淀、重置上下文。

### 方式 B：7 槽位独立运行（进阶，适合多窗口/多模型混搭）
将总控与 6 个正交业务角色分别挂载到不同会话或不同性价比模型池（L1–L4），通过 `<WORKSPACE>/control/task_board.md` 与回执闭环协作：

| 编号 | Skill 目录 | 角色定位 | 建议能力档 | 独占写入域 |
| :---: | :--- | :--- | :---: | :--- |
| `00` | [`job-board/SKILL.md`](job-board/SKILL.md) | 总控与协调 | L4 统筹 | `control/task_board.md`、`control/handoff_snapshot.md` |
| `01` | [`job-profile/SKILL.md`](job-profile/SKILL.md) | 画像与事实 | L3 严核 | `profile/` |
| `02` | [`job-collect/SKILL.md`](job-collect/SKILL.md) | 线索导入与整理 | L1/L2 批处理 | `jobs/` |
| `03` | [`job-match/SKILL.md`](job-match/SKILL.md) | JD 匹配与审单 | L2 筛审 | 审单记录与回执 |
| `04` | [`job-resume/SKILL.md`](job-resume/SKILL.md) | 简历定制 | L3 精磨 | `resumes/` |
| `05` | [`job-distill/SKILL.md`](job-distill/SKILL.md) | 知识沉淀与复述 | L2 复述 | `distill/`（原件库绝对只读） |
| `06` | [`job-interview/SKILL.md`](job-interview/SKILL.md) | 面试与复盘 | L3 实战 | `interviews/` |

## 标准化协作模板（`_templates/`）

- [`_templates/receipt.template.md`](_templates/receipt.template.md)：执行角色提交总控验收的回执模板
- [`_templates/proposal.template.md`](_templates/proposal.template.md)：向 `01·画像与事实` 提交新事实/新口径的 `PROP-*` 提案模板
- [`_templates/handoff-snapshot.template.md`](_templates/handoff-snapshot.template.md)：总控跨模型热交接的极薄快照模板（≤50 行）
