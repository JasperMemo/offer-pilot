# OfferPilot 本地看板

运行 `offer-pilot serve --workspace <WORKSPACE>`，默认访问 `http://127.0.0.1:19626/`。也可通过 `OFFER_PILOT_WORKSPACE` 指定工作区。尚未选择目录时可从首页初始化。仅依赖 Python 3.11+ 标准库和本地静态资源。

## HTTP 接口

成功响应直接包含结果字段，失败响应含 `error.code` 和 `error.message`。写操作遇到版本冲突时返回 409，请重新读取详情并核对变更。

| 路径 | 说明 |
| --- | --- |
| GET /health | 无需凭据，返回版本、端口、实例及工作区是否已配置、初始化 |
| GET /favicon.svg | 提供本地图标，缺失时返回 204。`/favicon.ico` 始终返回 204 |
| GET /api/meta | 返回工作区路径 `workspace`、初始化及只读状态、岗位预设、城市、方向、来源、AI 路由及提供方，以及 `workflow_tier`、`workflow_tiers`、有效的 `enabled_modules` 和 `agent_bundle`。未选目录时路径为空、接入包为 null |
| POST /api/onboarding | `action: "init"`，可传 `workspace`、`preset`、`city_groups`、`workflow_tier`（兼容 `tier`）、`enabled_modules`、`provider_mode`（clipboard / api / mcp）。API 模式可传 `provider`、`api_key_env` 和 `api_key`。用 `action: "switch"` 和 `workspace` 打开已初始化目录 |
| GET /api/board | 返回 `jobs`、`todos`、`sync_pending_count` 和 `summary`（`active`、`focused`、`interviews`、`todos`） |
| GET /api/board/{id} | 按主键或别名获取 `job`、`jd`、`todos`、`history` |
| POST /api/command | 顶层传 `op` 和引擎参数，岗位标识用 `job_id`。支持 `upsert_job`、`progress`、`add_todo`、`resolve`、`save_jd`、`propose_change`、`finalize_proposal`。进度动作用 `action`，附加值放入 `payload`，保存 JD 使用 `revision` |
| POST /api/clipboard/export | 传 `job_id`、`schema`、`profile_summary`，从已就绪的 JD 生成脱敏 `prompt` |
| POST /api/clipboard/parse | 传 `raw_text` 和 `expected_job_id`，只预览 `data` 和 `warnings` |
| POST /api/clipboard/apply | 用户核对后传预览的 `data`、`confirmed: true`、`version` 和 `request_id`，仅写入 `job_match_v1` 的匹配和风险摘要 |
| POST /api/import/preview | 传 `filename`、`content_base64` 和可选 `fmt`，本地预览 Excel（.xlsx）、CSV、Markdown、JSON、JSONL、TXT 的去重统计及前 50 条 `preview_items` |
| POST /api/import/commit | 核对后重传同一文件，导入全部去重结果。默认生成短名单，可传 `write_shortlist: false` 关闭。原始文件不落盘 |
| POST /api/import/screenshot-prompt | 可传 `source_hint` 和 `extra_note`，返回 `schema`、`fence_tag` 和供手动转录使用的 `prompt` |
| POST /api/import/screenshot-parse | 传 `raw_text`，仅预览 `job_import_v1` 回执，`requires_confirmation` 为 true |
| POST /api/import/screenshot-recognize | 传 `image_base64`、可选 `mime_type`（默认 image/png，也支持 image/jpeg 和 image/webp）及 `provider_name`（默认使用 `ai_routing.default`），向已配置的 HTTPS 视觉 API 发送截图，仅返回待确认预览 |
| POST /api/import/screenshot-apply | 人工核对后传 `data` 和 `confirmed: true`。重新校验后录入岗位，按需补全 JD 和风险，返回 `created`、`job` 和 `jd` |
| GET /api/resumes | 返回 `files`，仅含相对于 resumes 的 `path` 和字节数 `size`，跳过隐藏项和链接 |
| GET /api/materials | 返回画像摘要 `profile`、材料目录 `resumes_dir`、通用母版 `master_resumes`、定制简历 `tailored_resumes`、沟通草稿 `drafts` 和 `all_files`。已核实事实只统计已确认的 E1 和 E2 |
| GET /api/materials/preview?path=… | 传相对于 `resumes/` 的路径，子目录用正斜杠分隔。预览不超过 256 KiB 的 UTF-8 Markdown、TXT、JSON。PDF 仅返回元数据和空正文 |
| POST /api/materials/save | 传 `filename`（根目录下 1–120 字符的 .md、.txt 或 .pdf 文件名）和 `content` 或 `content_base64` 二选一。原子替换同名文件，返回 `saved` 和最新 `materials`。纯文本输入限 256 KiB，PDF 必须使用 Base64 且文件头为 `%PDF-` |
| GET /api/sync/pull?limit=50 | 读取本地增量事件，确认消费后向 POST /api/sync/ack 提交 `cursor`，值取自 `next_cursor` |
| POST /api/settings | 用 `config` 更新非敏感设置，用 `secrets` 传递环境变量名到密钥的映射。密钥只写入工作区 .env，返回更新后的元数据 |

在初始化参数或设置的 `config` 中，`workflow_tier` 可选 `lite`、`standard`（默认）或 `pro`。`enabled_modules` 是模块名到布尔值的覆盖表，允许的名称见 `workflow_tiers.pro.enabled_modules`，提交空对象可恢复档位默认值。`agent_bundle` 提供本机路径对应的接入提示词和 MCP 配置片段，复制给其他人前请检查路径信息。

## 本地安全边界

服务只绑定 IPv4 回环地址，严格检查 Host 和实际端口。首页仅向文档请求注入按 Host 派生的浏览器密钥和实例标识。所有 `/api/` 请求均须携带 `X-Board-Token`。服务重启后如收到 401，请重新加载首页。POST 还须带精确同源的 Origin、application/json 类型和非空请求体。请求体上限为 1 MiB，仅 `/api/import/*` 和 `/api/materials/save` 提高至 8 MiB。Base64 字段直接传编码正文，解码后文件限 5 MiB，截图限 4 MiB。

请先遮盖截图中的个人信息，再选择可信的视觉服务。直接识别要求带密钥的 `openai_compatible` 服务，缺少密钥会返回 `missing_api_key`，仍可手动使用剪贴板模式。HTTP 设置禁止写入可执行 CLI 命令及内联密钥。材料目录及其子路径排除隐藏文件、符号链接及目录联接点。设置 `OFFER_PILOT_MONITOR_ONLY=1` 后仍可预览，批量入库、截图应用和保存材料均返回 403。

所有响应禁用缓存、跨源资源共享和嵌入，使用严格 CSP。静态服务限定在静态目录和扩展名白名单内。请只打开可信的本地工作区。看板不自动投递或发送消息。
