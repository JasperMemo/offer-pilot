# OfferPilot（求职领航员）

> **Local-First, Human-in-the-Loop AI Job Search OS & Dashboard**
> 本地优先、人在回路、证据可追溯的通用 AI 求职工作台与方法论。

## 为什么做 OfferPilot？

大多数「AI 求职工具」容易滑向两个极端：要么堆砌零散的提示词模板，要么鼓励无底线自动海投、伪造简历和绕过平台限制。

**OfferPilot** 提出一套结构清晰、可复用、尊重求职者隐私与平台边界的开源方案：

1. **人在回路（Human-in-the-Loop）**：系统只负责整理、去重、初筛、提示风险与生成待核草稿；**永不自动投递、永不自动联系招聘方、永不绕过验证码或风控**。
2. **证据可追溯（E1–E4 Fact Verification）**：所有经历、量化结果与简历表述必须绑定真实证据引用；AI 不得编造、补造或夸大未确认内容。
3. **单一事实真源（Single Source of Truth）**：所有岗位状态、JD 正文、面试轮次与待办集中存储在本地 SQLite 数据库中，个人数据永远留在自己的电脑里。
4. **6 角色正交协作**：把复杂的求职流程拆成职责互不重叠的薄 Skill（可由不同 AI 代理承担，也支持单人纯手动使用）。
5. **轻量离线看板**：Python 标准库本地服务 + Tailwind CSS v4 / DaisyUI v5 离线纯 CSS，零外链 CDN、CSP `default-src 'self'`、内存瞬切导航与内聚详情抽屉。

## 模块结构（规划中）

```text
offer-pilot/
├── methodology/              # 通用求职方法论与 E1–E4 证据分级规范
├── skills/                   # 6 角色 + 总控的跨代理薄 Skill 模板
├── core/                     # 通用存储、状态机、JD 统一读写 CLI 与同步协议
├── dashboard/                # 本地优先 Web 看板（离线纯 CSS + 轻量 JS）
├── collectors/               # 可插拔线索导入协议与合规公开示例
├── examples/demo-workspace/  # 100% 合成虚构数据体验库（开箱即跑）
├── docs/                     # 架构切分文档与研发交接简报
└── scripts/privacy_guard.py  # 提交前隐私与本机绝对路径扫描门禁
```

## 状态与路线图

当前仓库处于 **Phase 0（骨架与架构定型期）**，详见 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)。

- [ ] **Phase 0**：仓库骨架、隐私门禁、架构切分与 Worktree 规范
- [ ] **Phase 1**：`methodology/` 方法论与 `skills/` 通用 6 角色模板
- [ ] **Phase 2**：`core/` 配置外置化引擎（支持 `--workspace` 任意个人目录）
- [ ] **Phase 3**：`dashboard/` 脱敏抽象与离线构建管道迁移
- [ ] **Phase 4**：`examples/demo-workspace/` 合成体验库、文档完善与公开评审

## 隐私与开源合规

- 本仓库**不包含任何真实个人信息、求职记录、简历 PDF、平台登录态或本机私有路径**。
- 所有提交均须通过 `python -B scripts/privacy_guard.py` 检查。
- 请使用者自行遵守各招聘平台服务条款与当地法律法规。

## License

[MIT](LICENSE)
