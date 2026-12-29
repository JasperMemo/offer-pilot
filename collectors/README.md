# 本地岗位导入与初筛

仅处理用户提供的本地文件、链接和粘贴文本。导入器不访问链接、不登录、不投递、不联系招聘方。示例均为合成数据。

## 准备输入

文本文件使用 UTF-8，允许 BOM。JSONL 每行一个对象，JSON 接受数组或 `{"items": [...]}`。TXT 按一条手动粘贴的岗位解析。Excel、CSV 与 Markdown 表格共用下列字段及中英文表头。Markdown 链接可写成 `[职位](https://jobs.example.test/101)`，正文内可用 `<br>` 换行。

| 字段 | 示例表头 | 说明 |
| --- | --- | --- |
| `company`、`title` | 公司、岗位 | 导入时必填 |
| `source_url` | 链接 | 可直达的 HTTP(S) 原址，去除敏感查询参数 |
| `channel`、`platform_job_id` | 渠道、职位ID | 渠道默认 `manual`，职位 ID 建议用字符串保留前导零 |
| `location`、`salary_text`、`role_track` | 地点、薪资、岗位方向 | 保留原文，并按配置归类城市 |
| `jd_body`、`notes`、`inbound_id` | JD、备注、邀约编号 | 正文与备注分开，邀约编号作为别名 |

```csv
公司,岗位,地点,薪资,链接,渠道,职位ID
示例科技,虚拟岗位,张江,15-45K,https://jobs.example.test/101,demo,001
```

### Excel 招聘表

高校就业中心的校招清单、公开招聘岗位表可以直接导入 `.xlsx`。解析只用 Python 标准库，无需安装 Excel 或第三方包。旧版 `.xls` 请先另存为 `.xlsx`。

- 把岗位表放在第一个工作表，首个非空行用作表头。若有合并的大标题或说明，请先移除。公司列可写「公司」「单位」「招聘单位」，岗位列可写「岗位」「职位」「岗位名称」，同一字段只保留一列。
- 可选列包括「城市」「工作地点」「待遇」「投递链接」「网址」「岗位职责」「职位描述」「来源」「备注」。空列不影响右侧字段。链接请填完整网址，职位 ID 建议设为文本。数字按存储值读取，公式只读已有缓存值。
- 文件上限为 5 MiB，包内 XML 和关系文件解压总量上限为 16 MiB。首张表最多 5000 行，含表头与已存储的空行。超限请拆分文件。加密、损坏的工作簿会被拒绝。

## 使用

将示例保存为工作区外的 `jobs.csv`，设置 `OFFER_PILOT_WORKSPACE` 指向个人工作区。先预演，核对后再执行最后一行。

```python
from collectors.normalizer import import_file_to_workspace
from core.config import resolve_workspace_path

ws = resolve_workspace_path()
print(import_file_to_workspace(ws, "jobs.csv", dry_run=True))
# 确认后执行
print(import_file_to_workspace(ws, "jobs.csv"))
```

文件类型默认按后缀识别，可传 `fmt="xlsx"`、`"jsonl"`、`"json"`、`"csv"`、`"md"` 或 `"txt"`。手动粘贴可按行写「公司：…」「岗位：…」「JD：…」，也可用关键字参数补齐字段。

```python
from collectors.importers import parse_manual_entry
from collectors.normalizer import normalize_and_filter, render_shortlist_markdown
from core.config import load_config

row = parse_manual_entry("https://jobs.example.test/101", company="示例科技", title="虚拟岗位")
print(render_shortlist_markdown(normalize_and_filter([row], load_config(ws))))
```

### 上传预览与确认

上传接口可把文件名和原始字节直接传给 `import_bytes_to_workspace`。文件名只用于识别格式，所有上传限 5 MiB，原文件不会保存到工作区。预览的 `preview_items` 最多返回批内去重后的前 50 条，包含清洗后的岗位摘要、城市归类、JD 状态和风险原因，省略正文与备注。汇总统计覆盖整个批次。预览不查询已有岗位，实际新增和更新数量以正式导入为准。

```python
from collectors.normalizer import import_bytes_to_workspace

preview = import_bytes_to_workspace(ws, filename=filename, data=data, dry_run=True)
print(preview["preview_items"])
# 用户核对后，使用同一份文件内容正式导入
result = import_bytes_to_workspace(ws, filename=filename, data=data)
```

## 核对结果

- 仅用 `canonical_url` 或同渠道平台职位 ID 去重，保留首个清洗后的直达链接。两种键指向批内不同岗位时提示核对。无键记录逐条保留，重复导入可能新增岗位。
- `config.json` 中的 `profile_preset` 选择 `presets` 下的 `risk_keywords`。人力资源、派遣、外包等信号及月薪上限达到下限三倍的区间会列出原因。可在预设或顶层设置 `salary_floor_k`（月薪千元），上限低于底线会提示。年薪、日薪和面议不推算。风险项全部保留。
- `total` 为输入数，`deduped` 为去重后条数，`duplicates` 为重复数。`created` 统计新建，`updated` 统计命中已有岗位（含无需修改），`risk_flagged` 统计需核对的岗位数。
- `jd_filled` 与 `jd_conflicts` 统计实际补写和新增冲突。不同完整正文进入人工核对，保留已确认正文及首个待处理冲突。`coverage_status` 仅描述本文件范围，空批次为 `empty`，有非 `ready` 岗位为 `partial`，其余为 `complete`。格式错误会报错。
- 正式导入按需初始化工作区，逐岗写入，默认替换本批 `jobs/shortlist.md` 和 `jobs/shortlist.jsonl`。JSONL 记录岗位 `id` 和 `jd_status`，正文通过引擎 `jd_get(id)` 读取。可用 `write_shortlist=False` 跳过导出。
- `dry_run=True` 只按输入和工作区配置预演，不访问数据库、不写文件。`OFFER_PILOT_MONITOR_ONLY=1` 下仅允许预演。
