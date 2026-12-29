# 总控热交接快照模板（`<WORKSPACE>/control/handoff_snapshot.md`，硬控 ≤50 行）

> 用于总控在跨模型/跨 Harness 切换或长会话收口时的 30 秒无损接管。只放 5% 热状态与指针，真源永远留在 `<WORKSPACE>` 对应目录。

- **快照时间**：`YYYY-MM-DD HH:MM +08:00`
- **当前主工作区**：`<WORKSPACE>`
- **画像状态**：`confirmed` / `pending_reverification`
- **本地同步队列游标**：`cursor-0`

## 当前活跃工单（仅列未闭环项）
| 工单编号 | 责任角色 | 状态 | 核心目标与产物指针 |
| :--- | :--- | :--- | :--- |
| `JOB-YYYYMMDD-001` | `03·JD 匹配与审单` | 待验收 | 审阅 `jobs/shortlist.md` 首批短名单 |

## 待用户拍板（Needs You）
1. （无 / 简述事项与选项）

## 环境与避坑备忘（仅保留当前有效项）
- （最多 3 条）

## 3 行无缝接管指令（发给新总控代理）
```text
请先依次阅读全局红线、skills/job-board/SKILL.md 以及 <WORKSPACE>/control/handoff_snapshot.md。
确认已接管唯一总控写权（仅维护 task_board.md 与本快照），不要通读历史归档目录。
请先核对上方活跃工单与待用户拍板事项，给我简洁的当前状态与下一步建议。
```
