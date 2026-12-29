# OfferPilot（求职领航员）

[English](README.en.md) · **简体中文**

> **Local-First, Human-in-the-Loop AI Job Search OS & Dashboard**
> 本地优先、人在回路、证据可追溯、零第三方依赖的开源通用 AI 求职操作系统与轻量看板。

## 3 分钟一行命令体验（零依赖）

仅需 **Python 3.11+**（无需 `pip install` 任何第三方包，无需 Node.js），克隆后直接运行：

```bash
python -B scripts/run_demo.py
```

系统将在临时目录生成 **36 条 100% 虚构合成岗位**（覆盖 7 种主状态、4 种 JD 状态含冲突对照、高风险改期/取消确认提案、代招风险与简历草稿占位），并自动在浏览器打开 `http://127.0.0.1:19626/`。

## 为什么做 OfferPilot？

1. **人在回路（Human-in-the-Loop）**：只做整理、去重、初筛、提示风险与草稿辅助；**永不自动投递、永不自动联系招聘方、永不绕过验证码或风控**。
2. **证据可追溯（E1–E4）**：所有简历表述与量化成果必须绑定一手证据引用，杜绝 AI 编造经历与数字。
3. **混合双轨真源**：高频结构化状态存在外部 `<WORKSPACE>/board/tracker.sqlite3`（SQLite WAL），长文档（画像、简历、面试复盘、经验总册）存明文 Markdown/JSON，个人数据永不入代码仓。
4. **求职管家单入口 + 7 角色正交薄 Skill**：普通用户只需与自带 `SOUL.md` / `AGENTS.md` / 自动上下文收口规则的「求职管家」对话；进阶用户可拆成 7 个正交薄 Skill 并行运转。
5. **三轨 AI 接入（零厂商绑定、不内置反代）**：
   - **剪贴板双向回环**：零配置、零 API 费通吃豆包 / Kimi / DeepSeek 网页版（`OFFER_PILOT_RESULT` 双容错围栏 + 预览确认入库）；
   - **标准 OpenAI-Compatible API**：支持豆包/火山方舟、DeepSeek、阿里百炼、本地 Ollama 与自建标准兼容网关（密钥仅存 `<WORKSPACE>/.env`）；
   - **跨 Harness 双向嵌套**：内置零依赖 `stdio` MCP Server（`offer-pilot mcp`，支持懒加载与只读监控隔离）、纯本地增量队列（`offer-pilot sync pull/ack`）与带只读护栏的 `local_cli` 适配器。
6. **轻量离线看板**：Python 标准库回环 HTTP 服务 + 零运行时静态前端（严格 CSP `default-src 'self'`、零外链 CDN、清爽浅色默认 + 深色切换、3 步冷启动向导）。

## 开始使用自己的外部工作区

```bash
# 1. 初始化你的个人外部工作区（请勿放在本代码仓内）
python -B -m core init --workspace /path/to/my-job-workspace --preset general_tech

# 2. 启动本地安全看板（也可省略 --workspace，直接用首页 3 步向导初始化）
python -B -m core serve --workspace /path/to/my-job-workspace

# 3. 批量导入本地 CSV / Markdown / JSONL 岗位文件（支持 --dry-run 预演）
python -B -m core import ./my_jobs.csv --workspace /path/to/my-job-workspace

# 4. 启动零依赖 stdio MCP Server 供 Codex / Claude Code / OpenCode / Cursor / DSH 接入
python -B -m core mcp --workspace /path/to/my-job-workspace

# 5. 一致性备份工作区（默认排除 .env 密钥）
python -B -m core backup --workspace /path/to/my-job-workspace --out /path/to/backup-01
```

> 也可通过 `pip install -e .` 或 `uvx` 使用统一 `offer-pilot` 命令；非技术用户可在 GitHub Releases 下载自动构建的 Win/Mac **免安装便携压缩包**双击启动。

## 模块导航

```text
offer-pilot/
├── methodology/              # 7 篇通用求职方法论（E1–E4、状态机、风控、管家与上下文治理）
├── skills/                   # 求职管家单入口（SOUL/AGENTS）+ 7 套跨代理薄 Skill 与模板
├── integrations/             # 跨 Harness 一键安装引导词、MCP/CLI 预设与 config.json 模板
├── core/                     # Python 3.11+ 纯标准库核心引擎、WAL、CLI、MCP Server 与剪贴板协议
├── dashboard/                # 仅监听 127.0.0.1 的本地安全看板服务与零运行时静态前端
├── collectors/               # 合规本地导入器（JSON/JSONL/CSV/Markdown/手动）与规则初筛
├── examples/demo-workspace/  # 100% 虚构合成体验库生成器（36 岗全状态覆盖）
├── docs/                     # 架构切分 [ARCHITECTURE.md] 与技术总方案 [TECH_SPEC.md]
├── tests/                    # 全量零依赖 unittest 套件 + CSP/安全守卫测试
└── scripts/                  # privacy_guard.py 隐私门禁、run_demo.py 与便携启动器
```

- 方法论总览：[methodology/README.md](methodology/README.md)
- 求职管家与 7 套薄 Skill：[skills/README.md](skills/README.md)
- 一键接入你的本地 Agent：[integrations/README.md](integrations/README.md)
- 架构切分与技术总方案：[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) · [docs/TECH_SPEC.md](docs/TECH_SPEC.md)

## 路线图状态

- [x] **Phase 0**：仓库骨架、隐私门禁、架构切分与 Worktree 规范
- [x] **Phase 1**：`methodology/` 方法论、`skills/` 求职管家 + 7 套薄 Skill、`integrations/` 跨 Harness 一键接入模板
- [x] **Phase 2**：`core/` 多预设配置引擎、SQLite WAL、JD & `sync pull/ack` CLI、轻量 MCP Server、剪贴板回环协议与单测
- [x] **Phase 3**：`dashboard/` 脱敏轻量看板（3 步冷启动向导、4 槽 MECE、剪贴板回环 UI、Provider 设置页、严格 CSP）与 `collectors/` 合规导入协议
- [x] **Phase 4**：`examples/demo-workspace/` 36 岗合成体验库、一行启动脚本、中英文文档、CI 与 Win/Mac 免安装便携包构建流

## 隐私与合规

- 本仓库**不包含任何真实个人信息、求职记录、简历 PDF、平台登录态或本机私有路径**。
- 所有提交均须通过 `python -B scripts/privacy_guard.py` 零命中检查与全量单测 `python -B -m unittest discover -s tests -v`。
- 模型账号、订阅与合规代理均由用户在自己的 Agent Harness 侧自行配置；OfferPilot 不内置任何逆向反代或自动化越权能力。

## License

[MIT](LICENSE)
