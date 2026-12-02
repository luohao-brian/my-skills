# 来源诊断

采集器逐来源记录请求结果、耗时和独立超时。一个来源失败时，其余来源继续采集；渲染直接使用已采集的候选条目。

## 字段含义

- `ok`、`error`：来源适配器是否完成，以及失败原因。`ok: true` 不表示该来源覆盖了整个时间窗口。
- `elapsed_seconds`、`timeout_seconds`：本轮来源耗时和独立硬超时。
- `raw`：来源适配器返回的条目数；`window_candidates`：通过时间窗口、必填字段和噪声过滤后的条目数。
- `unique_articles`、`unique_urls`、`exact_duplicate_rows`：按规范化 URL 与标题统计的文章键、URL 和精确重复行。共享一个日报落地页的不同标题保持独立。
- `diagnostics.candidate_rows`：各来源候选行总数；`diagnostics.unique_articles`：跨来源的不同文章键数。`render` 在输出新闻列表时折叠跨来源的精确重复。

## 来源覆盖

- RSS：读取配置的 feed 当前返回的条目并按时间窗口过滤，不追溯 feed 未提供的历史条目。36氪当前配置的是综合资讯 RSS，包含非 AI 文章。
- AIHOT：公开 API 要求请求声明支持压缩。采集器发送 `Accept-Encoding: gzip` 并解压响应。若返回 HTTP 406，检查请求头是否被客户端或代理改写。见 [AIHOT API 文档](https://aihot.news/agent?tab=api)。
- 钛媒体 Edge：先读取作者页，再读取窗口涉及日期的日报页。每篇日报的子条目带日报发布时间；一轮采集可能请求多篇日报。
- 猫目：读取 `/news` 首页当前可见的快讯卡片及每条 `<time dateTime>`。首页有分页，当前策略只覆盖第一页；`ok: true` 表示该页解析成功，不表示覆盖了完整 72 小时。
- 来源 `ok: true` 且 `raw: 0` 时，只说明适配器没有返回条目。若页面仍有新闻，检查当前页面结构与适配器；不要把解析为空当成窗口内无新闻。
