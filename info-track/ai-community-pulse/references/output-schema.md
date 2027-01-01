# 采集结果结构

顶层对象包含：

```json
{
  "window": {"start": "ISO-8601", "end": "ISO-8601", "hours": 72},
  "schedule": {"weekly_active": false, "skipped_sources": ["producthunt", "polymarket", "zhihu", "bilibili"], "weekly_limit": 2},
  "sources": {
    "hackernews": {
      "ok": true,
      "count": 12,
      "matched": 8,
      "selected": 5,
      "channels_configured": 5,
      "deduplicated": 4,
      "topics": {"sysadmin": 0, "workflows": 0, "models": 2, "agents": 1, "systems": 1, "semiconductors": 0},
      "channels_with_candidates": 3,
      "error": null
    }
  },
  "candidates": []
}
```

每个候选包含：

```json
{
  "title": "原始标题或市场问题",
  "url": "原始社区链接",
  "summary": "原始正文、tagline 或市场摘要的短摘录",
  "date": "ISO-8601 或 null",
  "source": "平台标识",
  "channel": "固定频道、账号、subreddit、节点或 Feed 名称",
  "topic": "sysadmin | systems | agents | workflows | models | semiconductors",
  "signal": "practice | technical | discussion | market",
  "cadence": "daily | weekly",
  "kind": "community | product | prediction_market",
  "metrics": {}
}
```

约束：

- `sources` 必须记录所有尝试的平台；失败不能静默丢弃。
- `count` 是原始读取条数，`matched` 是话题和时间或快照匹配数，`selected` 是再经过内容筛选的去重前候选数。原生转发在匹配前跳过。
- `signal` 标记实践、技术、社区讨论或市场定价。缺少实操用词的相关帖子保留为 `discussion`，供跨来源核对。
- `cadence` 区分日常和低频入口。`weekly.iso_weekday` 使用北京时间的 ISO 星期，7 表示周日。低频频道在采集前并入当期固定名单，其他日期不请求。整个平台跳过会记入 `schedule.skipped_sources`，部分频道失败记入 `sources.<source>.warning`。
- 周日低频来源只作补充，编辑时保留有增量证据的主题。全量候选供核验，`render` 按专题预览，预览范围不限制成稿。
- `channels_configured` 是去重后的固定入口数；`deduplicated` 是按原始 URL 去重后的候选数；`topics` 是这些去重候选的主题分布；`channels_with_candidates` 是实际产生候选的固定频道数。
- `date: null` 表示平台榜单未提供可用发布时间。
- `prediction_market` 的 `metrics` 可包含 `probability`、`volume24hr`，但概率不得转述为事实。
- 不输出跨平台绝对分数、RRF、热度状态或可信度状态。
