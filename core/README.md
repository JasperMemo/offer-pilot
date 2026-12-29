# core/ · OfferPilot 零依赖核心引擎

> Python 3.11+ 纯标准库实现（零强制第三方依赖），通过 `--workspace` 或环境变量 `OFFER_PILOT_WORKSPACE` 定位外部个人工作区。

## 模块清单

| 文件 | 职责 |
| :--- | :--- |
| `core/config.py` | 外部工作区路径解析、多预设 `config.json` 深度合并、`<WORKSPACE>/.env` 密钥物理分离与 `init_workspace` |
| `core/db.py` | SQLite WAL（`busy_timeout=10000`）连接工厂、幂等建表、Online Backup 一致性备份与 SHA-256 清单 |
| `core/models.py` | 7 态主状态机推导、10 位规范主键、标准枚举与 `CoreError` 结构化异常 |
| `core/mask.py` | 手机号/邮箱/密码/敏感 URL 参数脱敏清洗与 `source_url` / `canonical_url` 分离 |
| `core/engine.py` | 防误合并别名、JD 四态引擎、版本乐观锁、`request_id` 幂等、防复活待办、高风险三态确认与 `sync pull/ack` |
| `core/clipboard_protocol.py` | 面向豆包/Kimi/DeepSeek 网页版的 `OFFER_PILOT_RESULT` 双容错任务包导出与回执解析 |
| `core/providers.py` | 三轨 AI Provider 运行时（`clipboard_handoff` / `openai_compatible` / 带安全护栏的 `local_cli`） |
| `core/mcp_server.py` | 纯标准库 JSON-RPC 2.0 over stdio 轻量 MCP Server（支持 `OFFER_PILOT_MCP_LAZY=1` 懒加载与 `OFFER_PILOT_MONITOR_ONLY=1` 只读隔离） |
| `core/cli.py` | 统一 `offer-pilot` CLI 入口（`init` / `status` / `jd` / `sync` / `mcp` / `clipboard` / `backup` / `serve`） |
