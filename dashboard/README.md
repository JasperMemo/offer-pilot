# OfferPilot 本地看板

运行 `offer-pilot serve --workspace <WORKSPACE>`，默认访问 `http://127.0.0.1:19626/`。也可通过 `OFFER_PILOT_WORKSPACE` 指定工作区。尚未选择目录时可从首页初始化。仅依赖 Python 3.11+ 标准库和本地静态资源。

## HTTP 接口

成功响应直接包含结果字段，失败响应含 `error.code` 和 `error.message`。写操作遇到版本冲突时返回 409，请重新读取详情并核对变更。

| 路径 | 说明 |
| --- | --- |
| GET /health | 无需凭据，返回版本、端口、实例及工作区是否已配置、初始化 |
| GET /api/meta | 返回 `initialized`、`workspace_configured`、`profile_preset`、`presets`、`city_groups`、`role_tracks`、`source_labels`、`provider_mode`、`ai_routing` 和 `providers` 数组 |
| POST /api/onboarding | `action: "init"`，可传 `workspace`、`preset`、`city_groups`、`provider_mode`（clipboard / api / mcp）。API 模式可传 `provider`、`api_key_env` 和 `api_key`。用 `action: "switch"` 和 `workspace` 打开已初始化目录 |
| GET /api/board | 返回 `jobs`、`todos`、`sync_pending_count` 和 `summary`（`active`、`focused`、`interviews`、`todos`） |
| GET /api/board/{id} | 按主键或别名获取 `job`、`jd`、`todos`、`history` |
| POST /api/command | 顶层传 `op` 和引擎参数，岗位标识用 `job_id`。支持 `upsert_job`、`progress`、`add_todo`、`resolve`、`save_jd`、`propose_change`、`finalize_proposal`。进度动作用 `action`，附加值放入 `payload`，保存 JD 使用 `revision` |
| POST /api/clipboard/export | 传 `job_id`、`schema`、`profile_summary`，从已就绪的 JD 生成脱敏 `prompt` |
| POST /api/clipboard/parse | 传 `raw_text` 和 `expected_job_id`，只预览 `data` 和 `warnings` |
| POST /api/clipboard/apply | 用户核对后传预览的 `data`、`confirmed: true`、`version` 和 `request_id`，仅写入 `job_match_v1` 的匹配和风险摘要 |
| GET /api/resumes | 返回 `files`，仅含相对于 resumes 的 `path` 和字节数 `size`，跳过隐藏项和链接 |
| GET /api/sync/pull?limit=50 | 读取本地增量事件，确认消费后向 POST /api/sync/ack 提交 `cursor`，值取自 `next_cursor` |
| POST /api/settings | 用 `config` 更新非敏感设置，用 `secrets` 传递环境变量名到密钥的映射。密钥只写入工作区 .env，返回更新后的元数据 |

## 本地安全边界

服务只绑定 IPv4 回环地址，严格检查 Host 和实际端口。首页仅向文档请求注入按 Host 派生的浏览器密钥和实例标识。所有 `/api/` 请求均须携带 `X-Board-Token`。服务重启后如收到 401，请重新加载首页。POST 还须带精确同源的 Origin、application/json 类型和 1 至 1,048,576 字节的请求体。

所有响应禁用缓存、跨源资源共享和嵌入，使用严格 CSP。静态服务限定在静态目录和扩展名白名单内。请只打开可信的本地工作区。看板不自动投递或发送消息。
