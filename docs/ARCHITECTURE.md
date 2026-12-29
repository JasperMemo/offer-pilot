# OfferPilot 架构切分与抽象设计书

> 目标：将真实求职实战中验证有效的协作方法与轻量工具，抽象为**零私有路径、人人可用、本地优先、人在回路**的开源求职操作系统。
> 完整技术选型、存储与三轨接入工程契约见 [docs/TECH_SPEC.md](TECH_SPEC.md)。

## 一、核心设计原则

1. **引擎与数据彻底解耦**：仓库内只放通用方法论、代码、Schema 与 100% 虚构的 Demo 数据；用户的真实画像、简历、岗位库与面试记录始终存放在外部 `--workspace` 目录。
2. **渐进式披露（薄 Skill 协议）**：避免把所有提示词塞进一个超长系统指令，按职责拆成彼此正交的薄 Skill，降低上下文消耗、提高稳定性。
3. **单一写权与状态机防护**：高风险变更（取消面试、改期、覆盖本人确认过的事实）必须经过显式确认，自动导入只能“补空”或“提议”，绝不静默覆盖人工决定。
4. **离线轻量优先**：看板采用 Python 标准库 HTTP 服务 + 预编译纯静态 CSS（Tailwind CSS v4 + DaisyUI v5），默认严格 CSP `default-src 'self'`，零外链 CDN、零重型前端运行时。
5. **合规边界前置**：只提供整理、去重、初筛、跟踪与草稿辅助能力；投递与沟通动作永远由求职者本人在原站完成。

## 二、5 层模块化切分

### 1. `methodology/`、`skills/` 与 `integrations/`（方法论、管家单入口与跨 Harness 接入层）
- **方法论文档（`methodology/`）**：
  - E1–E4 证据分级与事实核验规则（严防 AI 编造经历与数字）
  - 单一事实真源、唯一写权、JD 四态与状态机防护
  - 岗位四维评估、覆盖完整性声明、无工具降级与防外包/代招/虚标识别清单
  - 人机协作红线、平台合规与隐私隔离
  - 渐进式披露、7 角色多代理协作与长会话收口协议
  - 知识蒸馏、脱稿复述与面试 5 段式复盘闭环
  - **求职管家单入口、自动上下文治理与跨 Harness 双向嵌套契约**
- **双模式 Skill 套件（`skills/`）**：
  - **默认单入口「求职管家（`skills/pilot-steward/`）」**：自带 `SOUL.md` + `AGENTS.md` + 极薄 `MEMORY.template.md`（≤80 行），面向普通用户自动管理上下文、定时沉淀与收口，后台按领域派发任务
  - **7 个正交角色模板（`skills/job-*/`）**：`job-board`（总控）、`job-profile`（画像与事实）、`job-collect`（线索导入）、`job-match`（JD 匹配与审单）、`job-resume`（简历定制）、`job-distill`（知识沉淀）、`job-interview`（面试与复盘），配套 `_templates/` 标准回执/提案/交接快照
- **跨 Harness 一键接入模板（`integrations/`）**：
  - `workspace-config.template.json`（内置泛研发/产品运营/通用职能多预设模板、城市归类、OpenAI-Compatible API + `local_cli` 混搭路由与上下文治理参数）
  - `harnesses/mcp-clients.json`、`harnesses/local-cli-presets.json` 与 `harnesses/steward-install-prompt.md`（丢给任意本地 Agent 一键安装）

### 2. `core/`（核心数据引擎、CLI 与轻量 MCP Server）
- 通用配置加载器（`--workspace` / `OFFER_PILOT_WORKSPACE` 读取 `workspace/config.json` 多预设配置），彻底消除硬编码路径
- SQLite（WAL + `busy_timeout`）本地持久化存储与迁移脚本
- 岗位别名合并（禁止仅按公司名/相似标题误合并）
- JD 统一读写模块与 CLI（`jd get` / `jd put`，支持 `missing/partial/ready/conflict`）
- 岗位主状态机（待决定 → 沟通中 → 准备简历 → 已发简历 → 面试中 → Offer与谈薪 → 已结束）
- 人工待办、派生待办防复活与高风险变更确认状态机
- **纯本地增量同步队列 + CLI（`sync pull` / `sync ack`，游标去重与 `MONITOR_ONLY` 只读隔离）**
- **内置轻量 MCP Server（`offer-pilot mcp`，stdio 懒加载工具面，与 CLI 共享同一套状态机保护）**
- **AI Provider 运行时抽象（`openai_compatible` 标准自定义 `base_url` + `local_cli` 带只读/工作区安全护栏；绝不内置破解反代）**

### 3. `dashboard/`（本地轻量求职看板）
- **4 槽 MECE 一级导航**：
  - `今日待办`（默认首页：4 格全局脉搏条 + 待办事项 + 重点推进岗位）
  - `全部岗位`（4 个零重叠切片：全部活跃 / 待筛推荐 / 主动邀约 / 推进中；常驻搜索、状态、智能城市归类下拉、岗位方向下拉；4 格精简「更多筛选」；多选底部单行悬浮批量条）
  - `简历与材料`（定制简历包预览、通用应急简历、反馈记录与本机草稿）
  - `归档`（已结束岗位检索与一键恢复）
- **全局常驻动作**：`＋ 录入链接`、`同步给助手 · N`、深浅色一键切换（默认清爽浅色）
- **性能基线**：切页内存瞬切（≤ 30ms）、按需懒加载、只读连接无写锁竞争、移除重绘卡顿滤镜
- **视觉方案**：Tailwind CSS v4 + DaisyUI v5 离线编译单份纯 CSS + 内联 Lucide SVG 图标（零外链）

### 4. `collectors/`（可插拔线索导入协议）
- 定义统一的岗位 JSON / JSONL 导入 Schema
- 内置零风险基础导入器：手动链接录入、粘贴文本、Markdown/CSV 批量导入
- 抽象去重与规则初筛管道，支持用户自行挂载合规的公开数据源适配器

### 5. `examples/demo-workspace/` 与 `scripts/privacy_guard.py`
- **合成体验库**：包含 30–50 条 100% 虚构的岗位、JD、面试场次与合成简历占位，克隆仓库后一行命令即可启动体验完整看板
- **隐私门禁**：提交前扫描所有受追踪文件，拦截手机号、Token/Cookie、个人绝对路径与敏感目录名

## 三、分阶段 Worktree 开发路线图

| 阶段 | 建议 Worktree 分支 | 核心交付物 | 验收标准 |
| :--- | :--- | :--- | :--- |
| **Phase 0** | `main`（当前） | 仓库骨架、LICENSE、AGENTS、架构书、`privacy_guard.py` | 门禁 0 命中，远端 Private 仓同步 |
| **Phase 1** | `feat/methodology-skills` | `methodology/`（7 篇通用规范）+ `skills/`（求职管家单入口 + 7 套薄 Skill + 模板）+ `integrations/`（跨 Harness 一键接入预设） | 脱敏完整、零本机路径、新用户可直接照做 |
| **Phase 2** | `feat/core-engine` | `core/`（多预设 `config.json`、SQLite WAL、JD CLI、状态机、纯本地 `sync pull/ack`、`offer-pilot mcp`、Provider Runtime 抽象、单测） | 全量单测通过，支持任意 `--workspace` |
| **Phase 3** | `feat/dashboard-oss` | `dashboard/`（Python 服务、前端瞬切、Tailwind/DaisyUI 构建脚本、安全守卫测试） | 无头浏览器 0 报错/0 CSP 违规，浅/深色正常 |
| **Phase 4** | `feat/demo-workspace` | 合成体验库、一键启动脚本、中英文快速上手 README 与截图 | 全新环境 3 分钟内跑通 Demo |

## 四、已拍板架构决策（ADR 摘要）

1. **ADR-01（推进顺序）**：采用「文档与协议先行」，优先完成并验收 Phase 1（方法论、管家与 7 套薄 Skill、跨 Harness 接入契约），再进入 `core/` 与 `dashboard/` 代码实现。
2. **ADR-02（配置外置化）**：在 `<WORKSPACE>/config.json` 内置多套通用预设模板（泛研发、产品/运营、通用职能及常见城市归类），用户可自由增删覆盖，源码零硬编码。
3. **ADR-03（外部同步解耦）**：采用**纯本地增量队列 + CLI（`sync pull` / `sync ack`）**，并与内置轻量 `offer-pilot mcp` 共享同一套状态机内核，不绑定任何私有 Bot 或云端 Webhook。
4. **ADR-04（跨 Harness 接入与合规边界）**：OfferPilot **绝不内置**任何逆向网页 Cookie/Session 反代能力；用户模型账号、订阅套餐与合规网关完全由用户在自己选择的 Harness 侧配置。OfferPilot 通过标准 `stdio` MCP、标准 OpenAI-Compatible API（自定义 `base_url`）与带只读/工作区安全护栏的 `local_cli` 适配器对接任意 Harness，并提供一键接入模板。
5. **ADR-05（普通用户零门槛交互）**：引入「求职管家（`pilot-steward`）」单入口（`SOUL.md` + `AGENTS.md` + ≤80 行 `MEMORY.md`）与系统级自动上下文沉淀/收口规则，同时与 7 槽位进阶模式共享同一份 `<WORKSPACE>`。
