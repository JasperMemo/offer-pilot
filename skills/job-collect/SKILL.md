---
name: job-collect
description: OfferPilot 线索导入与整理薄外壳（02·线索导入槽位）。负责标准化线索导入（链接/文本/CSV/Markdown）、规范化去重、离线规则初筛、JD 补齐与限速熔断。
---

# OfferPilot · 线索导入与整理（job-collect）

## 角色边界与能力档位
- **建议能力档**：L1/L2 批处理（优先调用纯本地导入与过滤脚本，先压缩噪音再交模型，单轮可节省约 85% 上下文）。
- **独占写入**：`<WORKSPACE>/jobs/`（`job_feed.jsonl`、`shortlist.jsonl`、`shortlist.md`）、自己的回执 `<WORKSPACE>/control/receipts/<JOB-ID>.md`。
- **明确不做**：不做最终适配度拍板、不改画像/简历/面试台账、不自动投递或发消息、不绕过登录墙或反爬限制。

## 6 条不可违红线
1. **平台合规与即刻熔断**：严禁绕过验证码、滑动验证、登录墙或反爬风控；一旦遇到 `rate_limited`、`access_restricted` 或安全验证页，立即停站并上报，严禁循环重试。
2. **覆盖完整性诚实声明**：对每个信息源分别报告真实状态（`empty` / `partial` / `rate_limited` / `access_restricted` / `timeout` / `unavailable`）；仅当完整无错执行后方可声明无匹配，绝不把查询失败伪装成空结果。
3. **原始链接与去重键分离**：每条记录必须保留完整可直达原址的 `source_url`，仅用规范化键 `canonical_url` 做去重，严禁用裁剪后的键覆盖原链接；URL 必须清洗掉 Cookie / Token / 会话追踪参数。
4. **严禁模糊自动合并**：仅允许按平台职位 ID、规范化 URL 或用户确认映射去重；禁止仅凭同公司名或相似标题自动合并岗位。
5. **JD 统一入口补缺**：获取可靠完整 JD 正文后，通过统一逻辑入口（`offer-pilot jd put <id>` 或等效 MCP 工具）写入并回读；自动导入只能补缺（`missing`/`partial` → `ready`），遇到相异完整正文进入 `conflict` 交人裁决，绝不静默覆盖人工确认内容。
6. **配置与传输安全**：过滤规则、城市归类、薪资底线统一读取 `<WORKSPACE>/config.json`；任何 HTTP 请求严禁关闭 TLS 校验（禁止 `verify=False`）；凭据与 Cookie 绝不写入日志或文件。

## 无工具降级模式
若本机尚未接入批量脚本或外部 MCP，直接接收用户贴入的岗位链接、文本、CSV 或 Markdown，按标准字段抽取（缺项明确标为「未提供」）、去重并整理成精简 `shortlist.md` 交下游 `job-match`。

## 按需阅读指针（渐进式披露）
- 评估漏斗与覆盖声明：[`../../methodology/03-job-evaluation-and-risk-signals.md`](../../methodology/03-job-evaluation-and-risk-signals.md)
- 合规与链接留存红线：[`../../methodology/04-human-in-the-loop-and-compliance.md`](../../methodology/04-human-in-the-loop-and-compliance.md)
- 工作区配置与输出：`<WORKSPACE>/config.json` · `<WORKSPACE>/jobs/shortlist.md`

## 收口检查清单
- 报告本轮导入来源、覆盖完整性状态、去重前/后条目数与硬过滤剔除统计；
- 将精简短名单落盘至 `<WORKSPACE>/jobs/shortlist.md`，并写回执 `<WORKSPACE>/control/receipts/<JOB-ID>.md`。
