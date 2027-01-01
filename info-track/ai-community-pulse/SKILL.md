---
name: ai-community-pulse
description: 从固定社区频道提炼模型评测、Agent 与开发工具、本地推理和芯片算力热点，汇总多方证据，补充 Linux 运维与产品实践，生成中文日报。
metadata: {"openclaw":{"skillKey":"ai-community-pulse","emoji":"🌐","homepage":"https://github.com/luohao-brian/my-skills/tree/main/info-track/ai-community-pulse","requires":{"bins":["python3","opencli"]},"install":[{"id":"opencli","kind":"node","package":"@jackwener/opencli","bins":["opencli"],"label":"Install OpenCLI"}]}}
---

# AI Community Pulse

## 执行目标

生成以具体社区话题为主体的中文日报。沿用模型与评测、Agent 与开发工具、AI 系统与本地推理、芯片与算力四个主题，综合不同社区的反馈、实测、争议及实际使用成本。Linux 系统管理、工作流与产品实践作为增量，优先选择能补充故障现象、操作条件、成本或业务结果的材料。

只使用 [references/channels.json](references/channels.json) 中本期启用的固定频道。保留对新发布的第三方评测、社区举证、使用体验和工程反馈。官方公告、新闻原文、代码仓库、论文和模型卡由其他追踪技能处理。排除 OpenClaw 及相关项目、纯额度或套餐讨论、促销与无信息量的转述。

## 执行步骤

1. 读取 [references/channels.json](references/channels.json)，以采集器按北京时间解析的日程为准。每周日才加入低频来源，仍取最近 72 小时。跳过的来源不补采。
2. 采集最近 72 小时的公开与登录态来源：

```bash
python3 {baseDir}/scripts/community_pulse.py collect \
  --hours 72 \
  --max-seconds 720 \
  --output ./outputs/community-pulse.json
```

目标网络需要代理时，在同一次采集命令中显式传入：

```bash
python3 {baseDir}/scripts/community_pulse.py collect \
  --hours 72 \
  --http-proxy <proxy-url> \
  --https-proxy <proxy-url> \
  --no-proxy <comma-separated-hosts> \
  --output ./outputs/community-pulse.json
```

3. 检查 JSON 中的 `schedule`、`sources` 和部分失败的 `warning`。`ok: false` 的登录态来源必须如实保留；不得用泛搜索结果伪装为固定频道数据。
4. 阅读完整的 `candidates`，按事件或同一技术问题归并来源。先整理四个原有主题，再补充运维和产品实践。保留有增量信息的独立链接，区分实测、项目方口径、用户报告、争议和待核验信息。`signal` 只提示阅读线索，讨论与标题也能补充证据。
5. 按 [references/brief-format.md](references/brief-format.md) 用中文撰写本期主线和专题正文。分析覆盖时遵循 [references/source-diagnostics.md](references/source-diagnostics.md)。下列 `render` 命令可预览各节的原帖，默认每节 12 条。预览范围不限制最终话题或来源数量，成稿前须回查完整 JSON。

```bash
python3 {baseDir}/scripts/community_pulse.py render \
  --input ./outputs/community-pulse.json \
  --output ./outputs/community-pulse.md
```

也可一次完成采集和预览。

```bash
python3 {baseDir}/scripts/community_pulse.py run \
  --hours 72 \
  --max-seconds 720 \
  --json-output ./outputs/community-pulse.json \
  --report-output ./outputs/community-pulse.md
```

## 采集边界

- X、Reddit、知乎、B站通过 OpenCLI 站点适配器串行读取已配置的 Chrome。逐来源采集并记录失败。某一站点缺少登录态或浏览器连接失败时，其他站点仍照常采集。
- HN、Bluesky、V2EX、Lobsters、LessWrong、Product Hunt 和 Polymarket 使用公开读取能力，不要求登录。
- `collect` 和 `run` 支持显式 `--http-proxy`、`--https-proxy` 与 `--no-proxy`。代理只作用于本次 Python 采集进程及其 OpenCLI 子进程，不持久化、不写入产物，也不读取 Agent 专属代理配置；`localhost`、`127.0.0.1` 和 `::1` 始终绕过代理，避免本地浏览器连接绕路。
- 代理参数覆盖 Python 公开 HTTP 请求和 OpenCLI 公共适配器；Chrome 登录态来源仍使用 Chrome 自身的网络配置。需要代理时必须在唯一一次采集命令中传入，不得在失败后另起 `curl` 补采。
- 采集器会输出来源进度并在 `--max-seconds` 预算内结束。启动后等待同一进程完成，不要因暂时没有新输出而重复运行。
- X 只采固定账号；Reddit 只采固定 subreddit；Bluesky 只采固定 Custom Feed；V2EX 只采固定节点；不得用通用 Web 搜索代替。
- Polymarket 只表达市场问题、当前概率和市场链接，标题加“预测市场”；概率不能写成事实。
- 只执行只读命令。禁止发帖、评论、点赞、关注、订阅或修改账号状态。

## 时间窗口

默认窗口为运行时刻向前连续 72 小时。只有配置中显式标记 `allow_undated` 的固定榜单快照可以在没有可用发布时间时保留，并在候选中标记 `date: null`；其他入口缺少可解析时间时不进入 72 小时候选。不得伪造发布时间。

## 输出合同

采集 JSON 必须符合 [references/output-schema.md](references/output-schema.md)。最终 Markdown 依次包含统计窗口、本期主线、四个固定主题、有材料的增量专题及采集状态。每个话题下列出实际使用的社区来源。飞书正文必须是综合后的中文成稿。
