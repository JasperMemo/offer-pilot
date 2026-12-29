# OfferPilot 技术选型与分发架构总方案（Tech Spec）

> 本文件固化经多轮架构评审拍板的 OfferPilot 技术栈、本地数据管理、三轨 AI 接入协议、安全护栏与分发路线图，作为 Phase 2（`core/`）、Phase 3（`dashboard/` + `collectors/`）与 Phase 4（`examples/demo-workspace/` + 便携发行包）的权威工程契约。

## 一、核心技术栈与演进基线

| 架构维度 | 确定选型 | 设计取舍与未来留口 |
| :--- | :--- | :--- |
| **目标用户策略** | 开发者 / AI 玩家优先跑通，架构同步预留非技术用户免安装便携包 | 兼顾早期快速落地与大众破圈体验 |
| **后端语言与运行时** | **Python 3.11+ 纯标准库（零强制第三方依赖）** | 极速落地、社区 PR 门槛低、离线便携打包体积可控；所有核心能力通过标准 HTTP JSON + SQLite 暴露，**未来可无痛替换或包裹 Tauri / Rust 原生壳，个人数据 100% 兼容** |
| **包结构与统一 CLI** | 标准 `pyproject.toml`，暴露单一命令 `offer-pilot` | 统一子命令：`init` / `serve` / `jd` / `sync` / `mcp` / `import` / `backup`；开发者支持 `git clone` / `pipx` / `uvx` 启动 |
| **MCP 协议实现** | 纯 Python 标准库手写轻量 **JSON-RPC 2.0 over stdio**（`core.mcp_server`） | 保持零三方依赖；支持 `OFFER_PILOT_MCP_LAZY=1` 懒加载精简工具面，底层直接复用 `core/` 状态机校验 |
| **前端 GUI 技术栈** | **零运行时轻前端**（原生 ES Module JS + 离线预编译 Tailwind CSS v4 / DaisyUI v5 单 CSS + 内联 Lucide SVG） | 运行零 Node.js 依赖、≤30ms 内存瞬切、默认严格 CSP `default-src 'self'`、零外链 CDN；同一套纯静态产物天然同时适配浏览器与未来 Tauri 桌面窗口 |
| **本地数据管理** | **混合双轨真源**（结构化高频状态入 `board/tracker.sqlite3` WAL；长文档入 `<WORKSPACE>` 明文 Markdown/JSON） | 兼顾看板毫秒级并发事务与 AI Agent / Obsidian 直接读写；配 `offer-pilot backup` 一键一致性备份导出 |
| **冷启动体验** | **内置 3 步网页 Onboarding 向导** | 选工作区或一键进入 100% 合成 Demo → 选行业/城市预设 → 选 AI 接入方式（剪贴板零配置 / 国内 API / 复制 MCP 配置） |
| **小白打包分发** | **GitHub Releases 免安装便携压缩包**（Phase 4 落地） | `--onedir` / 嵌入式 Python + 无黑框启动器 `.exe` + 托盘退出菜单 + 自动打开浏览器；免管理员权限、不改注册表、规避 `--onefile` 慢解压与杀软误报 |

## 二、混合双轨本地数据架构

所有用户真实数据一律存放在仓库外部的 `<WORKSPACE>`（通过 `--workspace <path>` 或环境变量 `OFFER_PILOT_WORKSPACE` 指定），严禁硬编码个人目录路径。

### 1. 结构化事务层（`<WORKSPACE>/board/tracker.sqlite3`）
- 强制开启 `PRAGMA journal_mode=WAL` 与 `PRAGMA busy_timeout=10000`，确保本地看板只读查询与 CLI/MCP 写入并发无写锁冲突。
- 负责管理：
  - `tracker_jobs`（10 位小写十六进制主键 `canonical_uid`、主状态、版本锁 `version`、关注/跳过标记与脱敏摘要）
  - `job_alias`（`alias PRIMARY KEY → canonical_uid`，严禁仅按公司名或相似标题自动合并）
  - `job_jd`（每岗唯一当前正文、来源、修订号 `revision`、状态 `missing/partial/ready/conflict` 与冲突待核记录）
  - `todos` 与 `todo_dispositions`（人工待办 + 稳定事件指纹派生待办防复活）
  - `confirmations`（高风险变更 `open / pending_apply / apply_failed` 三态事务确认）
  - `sync_queue`（纯本地增量变更队列，支持 `cursor / next_cursor / event_id` 幂等拉取与确认）

### 2. 明文文档层（人类与 Agent 友好）
- `<WORKSPACE>/config.json`：非敏感运行配置（行业预设、城市归类、岗位方向、端口、Provider 路由与上下文治理阈值）。
- `<WORKSPACE>/.env`：本地密钥文件（被 `.gitignore` 严格忽略，仅存放 API Key）。
- `<WORKSPACE>/profile/`、`jobs/`、`resumes/`、`interviews/`、`distill/`、`control/`：按唯一写权矩阵分目录沉淀 Markdown 与 JSON，支持任意本地 Agent 与笔记工具直接只读/按权协作。

### 3. 一致性备份与恢复
- `offer-pilot backup --workspace <WORKSPACE> --out <archive_dir>`：使用 SQLite Online Backup API 生成一致性数据库副本并校验 `PRAGMA integrity_check`，连同配置文件与明文目录摘要打包导出（自动排除临时缓存与 `.env` 密钥，或在用户显式声明时单独提示）。

## 三、三轨 AI 接入与双向嵌套协议

> **合规红线**：OfferPilot **绝不内置、不提供**任何逆向网页 Cookie/Session 或破解订阅套餐转为 API 的反代代码。用户模型账号、订阅套餐与网关路由完全由用户在自己的 Harness 侧管理。

### 轨 1：剪贴板双向回环（零成本通吃豆包 / Kimi / DeepSeek 网页版）
针对无 MCP、无 CLI、不想付费买 API 的普通求职者，看板与引擎原生支持剪贴板双向协作：
1. **导出任务包**：一键复制结构化任务提示词（仅拼入脱敏后的必要画像摘要 + 目标岗位 `ready` JD + 输出格式要求）；
2. **双容错围栏协议（`OFFER_PILOT_RESULT`）**：要求网页 AI 在回复末尾附带带标记的精简 JSON 代码块，例如：
   ````text
   ```OFFER_PILOT_RESULT
   {"schema":"job_match_v1","job_id":"abc123abcd","score":82,"tier":"A","match":"核心经验匹配","risk":"需核实出差频次"}
   ```
   ````
3. **容错解析 + 预览确认入库**：粘贴回看板时，`core/clipboard_protocol.py` 自动剥离前后客套废话、兼容全角标点/尾逗号/普通 `json` 代码块回退，并在前端弹出**结构化预览确认卡片**，经用户点击确认后才走状态机写入，绝不静默覆写人工事实。

### 轨 2：标准 OpenAI-Compatible API 直连
- 统一按标准 `/chat/completions` 协议调用用户配置的 `base_url` + `api_key_env` + `model`。
- 内置国内主流端点模板（豆包/火山方舟、DeepSeek、阿里百炼、本地 Ollama、自定义兼容网关）。
- **密钥与网络安全**：API Key 仅保存在环境变量或 `<WORKSPACE>/.env`；看板设置页支持录入并掩码写入 `.env`；本地服务强制仅监听 `127.0.0.1` 并执行 `Origin` / `Host` / 内容类型与请求体大小校验。

### 轨 3：跨 Harness 嵌套（`stdio` MCP + CLI + `local_cli`）
- **外层驱动内层**：
  - `offer-pilot mcp --workspace <WORKSPACE>`（标准 `stdio` JSON-RPC，默认 `OFFER_PILOT_MCP_LAZY=1` 懒加载工具面）；
  - `offer-pilot sync pull` / `offer-pilot sync ack <cursor>`（纯本地增量队列，后台巡检强制 `OFFER_PILOT_MONITOR_ONLY=1` 只读隔离）。
- **内层调度外层（`local_cli` 适配器）**：
  - 按 `integrations/harnesses/local-cli-presets.json` 调用用户本机已登录 CLI（Codex / Claude Code / OpenCode / Gemini CLI / 自定义 CLI）；
  - **强制安全护栏**：默认只读沙箱或严格限定工作目录 `<WORKSPACE>`、禁止隐式联网写操作与自动投递、强制执行超时、子进程严禁直写 SQLite，结果必须回传核心状态机或人工预览确认。

## 四、统一 CLI 命令面规划（Phase 2 契约）

```text
offer-pilot init     --workspace <path> [--preset general_tech|product_ops|general_functions]
offer-pilot serve    --workspace <path> [--port 19626] [--no-browser]
offer-pilot jd       get <job_id> | put <job_id>           # stdin UTF-8 JSON
offer-pilot sync     pull [--limit 50] | ack <cursor>      # 本地增量队列
offer-pilot mcp      --workspace <path>                    # stdio JSON-RPC MCP Server
offer-pilot import   <file> [--format jsonl|csv|md]        # 合规本地导入（Phase 2/3）
offer-pilot backup   --workspace <path> --out <path>       # 一致性备份校验
```

## 五、分阶段交付与质量门禁

1. **Phase 1（`feat/methodology-skills`）**：`methodology/`（7 篇）、`skills/`（求职管家单入口 + 7 套薄 Skill + 模板）、`integrations/`（一键接入预设）与本 `docs/TECH_SPEC.md`。
2. **Phase 2（`feat/core-engine`）**：`pyproject.toml` + `core/` 全部零依赖模块与完整 `unittest` 单测套件（覆盖配置/密钥分离、SQLite WAL 并发、防误合并别名、JD 四态、7 态主状态机、防复活待办、高风险三态确认、`sync pull/ack`、stdlib `mcp_server`、`OFFER_PILOT_RESULT` 容错解析与 `backup`）。
3. **Phase 3（`feat/dashboard-oss` + `feat/collectors-protocol`）**：`dashboard/` 脱敏迁移、3 步 Onboarding 向导、剪贴板双向回环 UI、Provider 设置页、离线 Tailwind v4/DaisyUI v5 构建、安全守卫与无头浏览器测试；`collectors/` 统一导入与规范化初筛。
4. **Phase 4（`feat/demo-workspace`）**：30–50 条 100% 合成体验库、中英文快速上手 README 与截图、GitHub Actions 自动构建 Win/Mac 免安装便携压缩包。

> 每阶段提交前必须通过全量单测与 `python -B scripts/privacy_guard.py` 0 命中门禁。
