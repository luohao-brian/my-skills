---
name: ai-community-pulse
description: 汇总 Linux 系统管理、AI 推理部署、Agent 工程、业务工作流、模型评测和算力的实操案例，生成中文社区日报。适用于跟踪排障、性能实测、业务复盘和高质量技术讨论。
metadata: {"openclaw":{"skillKey":"ai-community-pulse","emoji":"🌐","homepage":"https://github.com/luohao-brian/my-skills/tree/main/info-track/ai-community-pulse","requires":{"bins":["python3","opencli"]},"install":[{"id":"opencli","kind":"node","package":"@jackwener/opencli","bins":["opencli"],"label":"Install OpenCLI"}]}}
---

# AI Community Pulse

## 执行目标

优先回答读者今天能试什么、什么条件下会失败、如何验证。围绕 Linux 系统管理、AI 系统与本地推理、Agent 与开发工具、工作流与产品实践、模型与评测、芯片与算力编写中文日报。短命令、服务配置和复现条件明确的故障可以独立入选。发帖频率和互动数字不决定优先级。

只使用 [references/channels.json](references/channels.json) 中本期启用的固定频道。排除 OpenClaw 及其相关项目、额度与套餐、促销、基础购买问答、纯展示、重复转述与无实践细节的泛谈。官方公告、新闻、仓库、论文和模型卡由其他追踪技能处理。保留社区针对这些发布的独立实测和具体使用反馈。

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
4. 用 `render` 生成选题底稿。它保留原文用于核验。按 [references/brief-format.md](references/brief-format.md) 复核、合并同一事件并写成中文。先看故障、命令、对照数据和业务结果，信息不足时删去。每期最多 12 个话题，每节最多 3 个，每个频道最多 2 个。周日低频来源最多占 2 条，其他日期为零。不要按配额凑数。

```bash
python3 {baseDir}/scripts/community_pulse.py render \
  --input ./outputs/community-pulse.json \
  --output ./outputs/community-pulse.md
```

也可以一步完成：

```bash
python3 {baseDir}/scripts/community_pulse.py run \
  --hours 72 \
  --max-seconds 720 \
  --json-output ./outputs/community-pulse.json \
  --report-output ./outputs/community-pulse.md
```

## 采集边界

- X、Reddit、知乎、Linux.do、B站通过 OpenCLI 站点适配器串行读取已配置的 Chrome。逐来源采集并记录失败；某一站点缺少登录态或浏览器连接失败时，其他站点仍照常采集。Linux.do feed 需要登录。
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

采集 JSON 必须符合 [references/output-schema.md](references/output-schema.md)。最终 Markdown 必须符合 [references/brief-format.md](references/brief-format.md)，包含六个固定主题章节和“采集状态”。分析覆盖时遵循 [references/source-diagnostics.md](references/source-diagnostics.md)。没有候选的主题保留章节并写“本期无入选话题”。
