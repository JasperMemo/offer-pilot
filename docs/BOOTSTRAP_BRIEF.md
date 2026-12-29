# Bootstrap Brief（给首个架构与研发会话的交接书）

> 欢迎接手 **OfferPilot（求职领航员）** 开源孵化项目！

## 你的使命

将用户在真实求职过程中沉淀并验证有效的 **协作方法论 + 多角色 Skill + 核心数据引擎 + 本地轻量看板**，抽象、脱敏、拆分为一个结构清晰、零隐私、开箱即用的开源软件。

## 启动后立刻做的 3 件事

1. **只读消化上下文**：依次阅读 `AGENTS.md`、`docs/ARCHITECTURE.md` 以及本机被 `.gitignore` 忽略的 `LOCAL_REFERENCE.md`（若存在）。严格遵守 `LOCAL_REFERENCE.md` 中的只读白名单与绝对禁区。
2. **向用户汇报并对齐首期 MVP 范围**：
   - 用简洁简体中文复述你理解的项目边界、核心切分与隐私隔离机制；
   - 确认 Phase 1–4 的优先级（例如：是否先并行拆出 `feat/methodology-skills` 与 `feat/core-engine`，还是先打通可运行 Demo 看板）；
   - 确认开源面向的首批用户画像与城市/方向配置外置方式（避免把个人所在城市或行业写死在源码中，改成 `workspace/config.json` 可配置！）。
3. **提出首批 Worktree 拆单建议**：等待用户拍板后再通过 Git Worktree 开分支施工；每次提交前必须执行 `python -B scripts/privacy_guard.py` 确保零泄露。

## 关键工程提醒

- 所有源码和配置禁止写死本机路径，统一走 `--workspace` 或环境变量。
- 看板 UI 保留清爽浅色默认 + 一键切换深色、4 槽 MECE 导航、0ms 内存瞬切与精简筛选设计，并保留严格 CSP `default-src 'self'` 与离线编译纯 CSS 方案。
- 严禁将任何个人真实公司名、岗位库、简历 PDF、面试记录或凭据带入本仓库，哪怕在单测或示例里也不允许。
