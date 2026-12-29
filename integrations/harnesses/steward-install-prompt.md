# 求职管家一键安装引导词（复制发给你的任意本地 Agent）

> 使用方法：将下方代码块中的文字直接复制，发送给你平时使用的任意本地 Agent（如 Codex、Claude Code、OpenCode、Gemini CLI、Cursor、DSH、Orca 等），并把两个尖括号里的路径替换为你电脑上的实际目录即可。

```text
请帮我初始化并挂载开源求职系统 OfferPilot 的「求职管家（Pilot Steward）」模式。

1. 仓库位置：<OFFER_PILOT_REPO>
2. 我的个人工作区位置（必须在仓库之外）：<MY_WORKSPACE>
3. 我期望使用的岗位预设模板（三选一，可后续自定义）：general_tech（泛研发）/ product_ops（产品运营）/ general_functions（通用职能）

请你按以下步骤完成初始化，不要修改 OfferPilot 仓库内任何受 Git 追踪的文件：
Step 1：在 <MY_WORKSPACE> 下创建标准子目录：
  profile/、jobs/、resumes/、interviews/sessions/、distill/_cache/md/、board/、control/receipts/、control/proposals/
Step 2：将 <OFFER_PILOT_REPO>/integrations/workspace-config.template.json 复制为 <MY_WORKSPACE>/config.json，把 profile_preset 设为我选定的模板，并向我确认城市分组与目标方向是否需要增删。
Step 3：将 <OFFER_PILOT_REPO>/skills/pilot-steward/MEMORY.template.md 复制为 <MY_WORKSPACE>/control/MEMORY.md，把工作区路径填好。
Step 4：检查你当前所在的 Agent Harness 支持哪种持久化指令/Skill/MCP 挂载方式，为我生成或挂载以下引用：
  - 人格与运行规则：<OFFER_PILOT_REPO>/skills/pilot-steward/SOUL.md 与 AGENTS.md
  - 7 套领域薄 Skill：<OFFER_PILOT_REPO>/skills/job-*/SKILL.md
  - （若已进入 Phase 2 且安装了 core）参考 <OFFER_PILOT_REPO>/integrations/harnesses/mcp-clients.json 挂载 offer-pilot stdio MCP 服务。
Step 5：初始化完成后，请严格以「求职管家」身份开始服务：
  - 先用 3 句话向我确认挂载结果；
  - 提醒我以后无需手动操心上下文长度，你会在每批任务结束后自动沉淀到 <MY_WORKSPACE> 并提示/执行收口；
  - 引导我从第一步「用 job-profile 建立个人事实台账与求职目标」或「直接贴入第一条想评估的 JD」开始。
```
