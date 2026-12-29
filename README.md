# OfferPilot（求职领航员）

> **Local-First, Human-in-the-Loop AI Job Search OS & Dashboard**
> 本地优先、人在回路、证据可追溯的通用 AI 求职工作台与方法论。

## 为什么做 OfferPilot？

大多数「AI 求职工具」容易滑向两个极端：要么堆砌零散的提示词模板，要么鼓励无底线自动海投、伪造简历和绕过平台限制。

**OfferPilot** 提出一套结构清晰、可复用、尊重求职者隐私与平台边界的开源方案：

1. **人在回路（Human-in-the-Loop）**：系统只负责整理、去重、初筛、提示风险与生成待核草稿；**永不自动投递、永不自动联系招聘方、永不绕过验证码或风控**。
2. **证据可追溯（E1–E4 Fact Verification）**：所有经历、量化结果与简历表述必须绑定真实证据引用；AI 不得编造、补造或夸大未确认内容。
3. **单一事实真源（Single Source of Truth）**：所有岗位状态、JD 正文、面试轮次与待办集中存储在本地 SQLite 数据库中，个人数据永远留在自己的电脑里。
4. **单入口求职管家 + 7 角色正交协作**：普通用户只需与自带 `SOUL.md` / `AGENTS.md` / 自动上下文治理的「求职管家」对话；进阶用户可拆成 7 个正交薄 Skill 并行运转，一套工作区无缝兼容。
5. **跨 Harness 自由接入（零厂商绑定）**：支持标准 `stdio` MCP、`sync pull/ack` 本地队列、OpenAI-Compatible API（国内直连 API / 本地 Ollama / 自建标准兼容网关）与本机已登录 CLI 适配器。**OfferPilot 不内置任何逆向反代**，你的模型订阅与账号由你的 Harness 自主管理。
6. **轻量离线看板**：Python 标准库本地服务 + Tailwind CSS v4 / DaisyUI v5 离线纯 CSS，零外链 CDN、CSP `default-src 'self'`、内存瞬切导航与内聚详情抽屉。

## 模块结构

```text
offer-pilot/
├── methodology/              # 7 篇通用求职方法论（E1–E4、状态机、风控、管家与上下文治理）
├── skills/                   # 求职管家单入口（SOUL/AGENTS）+ 7 套跨代理薄 Skill 与模板
├── integrations/             # 跨 Harness 一键安装引导词、MCP/CLI 预设与 config.json 模板
├── core/                     # [Phase 2] 通用存储、状态机、JD/Sync CLI 与轻量 MCP Server
├── dashboard/                # [Phase 3] 本地优先 Web 看板（离线纯 CSS + 轻量 JS）
├── collectors/               # [Phase 2/3] 可插拔线索导入协议与合规公开示例
├── examples/demo-workspace/  # [Phase 4] 100% 合成虚构数据体验库（开箱即跑）
├── docs/                     # 架构切分文档（含 ADR）与研发交接简报
└── scripts/privacy_guard.py  # 提交前隐私与本机绝对路径扫描门禁
```

## 快速体验（Phase 1 现已可用）

- 读方法论总览：[methodology/README.md](methodology/README.md)
- 选单入口求职管家或 7 槽位 Skill：[skills/README.md](skills/README.md)
- 一键挂载到你现有的本地 Agent（Codex / Claude Code / OpenCode / Gemini CLI / Cursor / DSH / Orca）：[integrations/README.md](integrations/README.md)

## 状态与路线图

详见架构切分 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) 与技术选型总方案 [docs/TECH_SPEC.md](docs/TECH_SPEC.md)。

- [x] **Phase 0**：仓库骨架、隐私门禁、架构切分与 Worktree 规范
- [x] **Phase 1**：`methodology/` 方法论、`skills/` 求职管家 + 7 套薄 Skill、`integrations/` 跨 Harness 一键接入模板
- [x] **Phase 2**：`core/` 多预设配置引擎、SQLite WAL、JD & `sync pull/ack` CLI、轻量 MCP Server、剪贴板回环协议与全量单测
- [x] **Phase 3**：`dashboard/` 脱敏轻量看板（3 步冷启动向导、4 槽 MECE、剪贴板回环 UI、Provider 设置页、严格 CSP）与 `collectors/` 合规导入协议
- [ ] **Phase 4**：`examples/demo-workspace/` 合成体验库、文档完善与 Win/Mac 免安装便携压缩包 Release

## 隐私与开源合规

- 本仓库**不包含任何真实个人信息、求职记录、简历 PDF、平台登录态或本机私有路径**。
- 所有提交均须通过 `python -B scripts/privacy_guard.py` 检查。
- 请使用者自行遵守各招聘平台服务条款与当地法律法规。

## License

[MIT](LICENSE)
