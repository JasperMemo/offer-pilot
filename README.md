# OfferPilot（求职领航员）

[English](README.en.md) · **简体中文** · [零基础完整上手指南](docs/GETTING_STARTED.md)

> **Local-First, Human-in-the-Loop AI Job Search OS & Dashboard**
> 本地优先、人在回路、证据可追溯、零第三方依赖的开源通用 AI 求职操作系统与轻量看板。
> 无论你是**应届生 / 实习生 / 非技术求职者**，还是**多 Agent 深度玩家**，都能按需裁剪复杂度、在本地安全跑通整套求职流程。

---

## 刚搜到本项目，从哪开始？（30 秒速览）

1. **先看一眼效果（3 分钟零配置 Demo）**——仅需 Python 3.11+（零 `pip install`、零 Node.js）：
   ```bash
   python -B scripts/run_demo.py
   ```
   自动生成 **36 条 100% 虚构合成岗位**（涵盖 7 种主状态、4 种 JD 状态含冲突对照、高风险改期/取消确认提案、代招风险与简历占位），打开 `http://127.0.0.1:19626/`。
2. **开始用自己的求职工作区**（也可在 GitHub Releases 下载 Win/Mac 免安装便携压缩包双击启动）：
   ```bash
   python -B -m core serve
   ```
   首页内置 **3 步冷启动向导**：① 选外部工作区目录 → ② 选**复杂度档位**与行业预设 → ③ 选 AI 接入方式（剪贴板零配置 / 国内 API / 本地 Agent MCP）。
3. **读详细新手路径图**：移步 [docs/GETTING_STARTED.md](docs/GETTING_STARTED.md)（含 5 步路线图、资料放哪与隐私保护、哪些步骤可跳过、以及学校表格/政府官网/招聘站合规边界）。

---

## 按需裁剪：3 档求职复杂度（可简可繁）

不是每个求职者都需要全套重流程，你随时可以在向导或「设置」中切换档位或单选模块：

| 档位 | 适用人群 | 启用核心能力 | 可跳过 |
| :--- | :--- | :--- | :--- |
| **轻量极简档（`lite`）** | 应届生、实习生、非技术小白 | Excel/CSV/截图导入岗位 + 1 份通用简历 + 看板管进度 + 豆包/Kimi 剪贴板帮看 JD 避坑 | E1–E4 证据台账、逐岗定制简历、知识蒸馏、多 Agent |
| **标准实用档（`standard`）** | 大多数社招求职者 | 基础事实核对 + 看板全流程 + 重点岗独立简历草稿 + 面后复盘 | 重度知识蒸馏与多窗口编排 |
| **全功能领航档（`pro`）** | 资深求职者 / 多 Agent 玩家 | 完整 E1–E4 事实库 + 求职管家单入口 + 7 角色薄 Skill + 脱稿知识复述 + 本地 MCP/CLI 协同 | 全部开启 |

---

## 核心特性与合规边界

1. **网页独立可用 + 随时对话 AI 管家双轨合一**：
   - 脱离 Agent 也能在本地网页完成全部操作：顶栏直接上传 **原生 `.xlsx` Excel / CSV / Markdown / JSONL**（如学校就业办汇总表、招考职位表）预览去重入库、单条粘贴、**岗位截图转录辅助**，以及「简历与材料」三区块工作台（预览、新建、上传本地简历）。
   - 接上自己的本地 Agent 后，可随时与自带 `SOUL.md` / `AGENTS.md` / 自动上下文收口规则的「求职管家」自然聊天，网页与 Agent 共享同一份本地 SQLite WAL 真源。
2. **三轨 AI 接入（零厂商绑定、绝不内置反代）**：
   - **剪贴板双向回环（0 成本）**：一键复制任务包去**豆包 / Kimi / DeepSeek 网页版**，粘贴 `OFFER_PILOT_RESULT` 回执容错解析并预览确认入库；
   - **标准 OpenAI-Compatible API**：支持豆包/火山方舟、DeepSeek、阿里百炼、本地 Ollama 与自建兼容网关（密钥严格物理隔离在 `<WORKSPACE>/.env`）；
   - **跨 Harness 自动化配置**：前端自动填入真实工作区路径一键复制管家引导词与 MCP 片段，同时提供安全 CLI `offer-pilot setup-agent --target codex|claude|cursor|opencode --apply`（写前自动 `.bak` 备份）。
3. **不可逾越的人在回路与合规红线**：
   - **永不自动投递、永不自动给招聘方发消息、永不绕过验证码/登录墙**；
   - **严禁爬取政府官网、事业单位或受限站点**——请使用官方发布的 Excel 表格、手动粘贴或截图转录；
   - **严禁编造简历数字**（E1–E4 证据分级）与**个人数据物理隔离**（真实简历、合同、岗位库始终留在代码仓外的 `<WORKSPACE>`）。

---

## 常用命令行速查

```bash
# 初始化外部工作区（可选 --tier lite|standard|pro 与 --preset general_tech|product_ops|general_functions）
python -B -m core init --workspace /path/to/my-workspace --tier lite --preset general_tech

# 启动本地安全看板（严格仅监听 127.0.0.1，带严格 CSP 与防 DNS Rebinding 守卫）
python -B -m core serve --workspace /path/to/my-workspace

# 批量导入本地 Excel (.xlsx) / CSV / Markdown / JSONL（--dry-run 预演去重与风险）
python -B -m core import ./campus_jobs.xlsx --workspace /path/to/my-workspace --dry-run

# 自动生成或安全写入本地 Agent MCP 配置（默认预览，加 --apply 写前自动备份）
python -B -m core setup-agent --target codex --workspace /path/to/my-workspace

# 启动零依赖 stdio MCP Server（默认懒加载精简工具面）
python -B -m core mcp --workspace /path/to/my-workspace

# 一致性备份工作区（默认排除 .env 密钥）
python -B -m core backup --workspace /path/to/my-workspace --out /path/to/backup-01
```

---

## 目录与文档导航

```text
offer-pilot/
├── docs/                     # 新手指南 [GETTING_STARTED.md]、架构 [ARCHITECTURE.md]、技术方案 [TECH_SPEC.md]
├── methodology/              # 7 篇通用求职方法论（E1–E4、状态机、风控、管家与上下文治理）
├── skills/                   # 求职管家单入口（SOUL/AGENTS）+ 7 套跨代理薄 Skill 与模板
├── integrations/             # 跨 Harness 一键安装引导词、MCP/CLI 预设与 config.json 模板
├── core/                     # Python 3.11+ 纯标准库核心引擎、WAL、CLI、MCP Server、setup-agent 与剪贴板协议
├── dashboard/                # 仅监听 127.0.0.1 的本地安全看板服务与零运行时静态前端
├── collectors/               # 合规本地导入器（原生 .xlsx Excel / CSV / Markdown / JSONL）与规则初筛
├── examples/demo-workspace/  # 100% 虚构合成体验库生成器（36 岗全状态覆盖）
├── tests/                    # 全量零依赖 unittest 套件 + CSP/安全守卫测试
└── scripts/                  # privacy_guard.py 隐私门禁、run_demo.py 与便携启动器
```

## 隐私门禁与验证

```bash
python -B -m unittest discover -s tests -v
python -B scripts/privacy_guard.py
```

## License

[MIT](LICENSE)
