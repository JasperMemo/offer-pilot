# OfferPilot · AI 协作内核（AGENTS）

本仓库是一个**可公开开源**的通用求职软件与方法论项目，适配 Gemini、Claude、Codex、OpenCode 等多代理协作。

## 1. 启动阅读顺序

1. 本文件（`AGENTS.md`）
2. `docs/ARCHITECTURE.md`（模块切分、边界与路线图）
3. `docs/BOOTSTRAP_BRIEF.md`（首个会话的初始化任务书，仅初始化阶段必读）
4. 若当前本机存在未追踪的 `LOCAL_REFERENCE.md`，仅作**单向只读**设计参考地图使用。

## 2. 不可协商的红线

1. **零隐私入仓**：严禁向受 Git 追踪的文件提交任何真实全名、手机号、私人邮箱、真实公司/薪资/面试记录、Cookie、Token、凭据或本机绝对路径（Windows / macOS / Linux 个人目录路径）。
2. **提交前必跑门禁**：每次 `git commit` 前必须运行：
   ```bash
   python -B scripts/privacy_guard.py
   ```
   任何告警必须清零后方可提交。
3. **人在回路与平台合规**：OfferPilot 的代码、脚本与 Skill 模板**严禁**实现自动投递、自动发消息给招聘方、绕过验证码/登录墙或规避反爬限制的能力。
4. **事实可追溯**：示例数据与测试夹具一律使用 100% 虚构合成内容（如「示例科技」「虚拟岗位」）；文档中的方法论不得鼓励编造简历数字。
5. **严禁改动上游私有目录**：若通过本机 `LOCAL_REFERENCE.md` 参考上游私有实战目录，严格遵守**单向只读**，严禁写入、移动或删除上游任何文件，且绝不取消 `LOCAL_REFERENCE.md` 的 `.gitignore` 规则。

## 3. Git Worktree 与协作约定

- **`main` 分支保持干净可运行**；所有独立功能开发、模块迁移与重构均通过独立 Git Worktree 分支推进。
- 推荐按正交模块拆开并行 Worktree：例如 `feat/methodology-skills`、`feat/core-engine`、`feat/dashboard-oss`、`feat/demo-workspace`。
- 每个 PR / 合并需附简洁验证说明（单测、门禁脚本结果与必要的截图/实测指标）。
- 所有代码、测试、配置一律通过环境变量或 `--workspace <path>` 定位用户数据目录，**禁止硬编码任何个人目录路径**。
