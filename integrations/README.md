# OfferPilot 跨 Harness 接入与一键配置模板（Integrations）

> 本目录提供**开箱即用的跨 Agent Harness 接入模板与一键安装引导词**。
> 无论你平时使用 Codex CLI、Claude Code、OpenCode、Gemini CLI、Cursor、DSH、Orca，还是使用国内直连 API / 本地 Ollama，都可以直接将 OfferPilot 嵌套进你的工作流。

## 模型账号与合规边界说明（必读）

1. **OfferPilot 不内置、不提供任何破解或逆向网页反代能力**：你如何为自己的 Agent Harness（如 Codex、Claude Code、OpenCode、DSH 等）或外部合规网关配置账号、订阅套餐与模型路由，完全由你自己在 Harness 侧管理。
2. **OfferPilot 专注做好标准接入层**：
   - **外层接入（让你的 Agent 驱动 OfferPilot）**：通过标准 `stdio` MCP（`offer-pilot mcp`，Phase 2 落地）或本地 CLI（`offer-pilot sync pull/ack`、`jd get/put`）连入你的 `<WORKSPACE>`；
   - **内层调用（让 OfferPilot 调度你的算力）**：通过 `<WORKSPACE>/config.json` 配置标准 OpenAI-Compatible API（如 DeepSeek、阿里百炼、智谱、Kimi、本地 Ollama 或你自建的标准兼容网关）或本机已登录 CLI（`local_cli` 适配器）；
   - **无工具降级**：即便在 Phase 2 CLI/MCP 落地之前，或你当前没有任何 API/MCP，直接加载「求职管家」模板即可纯对话运转全套方法论。

## 最快上手方式：丢给你的 Agent 一键安装（推荐）

不想手动改配置文件？直接打开 [`harnesses/steward-install-prompt.md`](harnesses/steward-install-prompt.md)，复制里面的「一键安装引导词」发给你平时常用的本地 Agent（Codex / Claude Code / OpenCode / Cursor / DSH / Orca 等），让你的 Agent 自动帮你完成：
1. 在仓库外创建并初始化个人 `<WORKSPACE>` 目录；
2. 复制 `workspace-config.template.json` 为 `<WORKSPACE>/config.json` 并按你的目标行业套用预设模板；
3. 挂载求职管家三件套（`SOUL.md`、`AGENTS.md`、`MEMORY.md`）与 7 套薄 Skill；
4. 自动输出适配你当前 Harness 的 MCP / CLI 接线配置。

## 模板清单

| 文件 | 用途 | 适用阶段 |
| :--- | :--- | :--- |
| [`workspace-config.template.json`](workspace-config.template.json) | 个人 `<WORKSPACE>/config.json` 完整模板（含多行业/城市预设、API + `local_cli` 路由与安全护栏） | Phase 1 起可用，Phase 2 由 `core/` 自动解析 |
| [`harnesses/steward-install-prompt.md`](harnesses/steward-install-prompt.md) | 丢给任意本地 Agent 的一键安装引导词（自动初始化工作区与管家上下文治理） | 立即可用 |
| [`harnesses/mcp-clients.json`](harnesses/mcp-clients.json) | 标准 `stdio` MCP 客户端配置片段（适配 Claude Code / Codex / OpenCode / Cursor / Gemini CLI / DSH） | Phase 2 `offer-pilot mcp` 落地后即插即用 |
| [`harnesses/local-cli-presets.json`](harnesses/local-cli-presets.json) | 本机已登录 CLI 代理的非交互调用预设与安全护栏配置 | Phase 2/3 Provider Runtime 落地后即插即用 |
