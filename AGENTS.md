# Repository Guidelines

## 项目概览

这是一个面向 OpenClaw / 本地 Agent 的 skills 和插件源码仓库。当前按用途分成三类：

- `info-track/`：信息追踪和简报编排类规则型 skills
- `hermes-plugins/`：Hermes 插件源码
- `openclaw-skills/`：OpenClaw skills，采用 Markdown + references/templates/scripts 的渐进式加载实现

仓库不再维护 Rust workspace、预编译 CLI、tarball bundle 或 `dist/` 产物。

## 当前目录结构

- `info-track/ai-news/`：中文版 AI 新闻简报
- `info-track/ai-community-pulse/`：AI 社区与生态热点日报
- `info-track/ai-labs-tracker/`：AI 厂商产品、工程与研究动态追踪
- `info-track/ai-oss-models/`：Hugging Face AI 开源模型与数据集更新
- `hermes-plugins/hermes-ark-plugin/`：Hermes Ark 多模态插件
- `openclaw-skills/product-demo-video/`：实录、分镜、解说与产品演示视频交付
- `openclaw-skills/ark-file/`：方舟多模态文件管理
- `openclaw-skills/ark-seed-audio/`：场景音频生成、分轨和翻配
- `openclaw-skills/ark-tts/`：火山 Ark TTS
- `openclaw-skills/ark-stt/`：火山 Ark STT
- `openclaw-skills/ark-image-gen/`：火山 Ark 图像生成
- `openclaw-skills/ark-video-gen/`：火山 Ark 视频生成
- `openclaw-skills/ark-vision/`：Ark Agent Plan 图片理解
- `openclaw-skills/ark-search/`：Ark Agent Plan 搜索
- `openclaw-skills/ark-data-pro/`：Ark Agent Plan 专业数据集
- `openclaw-skills/my-knowledge-wiki/`：个人 Knowledge 服务查询
- `openclaw-skills/volc-search/`：火山引擎 WebSearch
- `openclaw-skills/popular-web-designs/`：通用 HTML/CSS 网站设计模板库
- `openclaw-skills/ppt-master/`：SVG/PPTX 演示文稿生成、转换与多层视觉校验
- `docs/OPENCLAW-SKILL.md`：本仓库采用的 OpenClaw skill 规范摘要
- `scripts/verify-repo.sh`：与具体 skill 解耦的仓库基础静态验证
- `scripts/verify-ark-skills.sh`：Ark skills 专项协议测试
- `scripts/verify-my-knowledge-wiki.sh`：个人 Knowledge 查询协议测试
- `scripts/verify-ppt-master.sh`：PPT Master 专项验证
- `scripts/verify-guizang-ppt-skill.sh`：Guizang PPT 专项契约、静态和可选视觉验证
- `scripts/verify-all.sh`：显式串联全部验证入口；日常局部改动不要默认使用

## 工作方式

- 如果任务是新增或修改某个 skill，先读对应目录下的 `SKILL.md`。
- 如果用户要找某个 skill，先在仓库根目录下查找 `info-track/*/SKILL.md` 和 `openclaw-skills/*/SKILL.md`，再确认路径，不要凭记忆猜。
- 如果任务涉及 OpenClaw metadata、触发描述、homepage、依赖或安装方式，优先修改对应 `SKILL.md`。
- 如果任务涉及火山 Ark 调用、签名、输出 JSON 或错误处理，修改对应 `openclaw-skills/<skill>/scripts/*.py`。
- 如果任务涉及 Hermes provider 行为，修改 `hermes-plugins/hermes-ark-plugin/`。
- 如果任务涉及 skill 标准或前台展示字段，以 `docs/OPENCLAW-SKILL.md` 和 `scripts/verify-repo.sh` 的仓库内合同为准；新增字段时先更新合同与校验器。

## 渐进式加载约定

- `SKILL.md` 只保留触发说明、必读文件、最小命令和执行合同。
- 细节放在 `references/`，按需加载。
- 模板资源放在 `templates/`；确定性实现放在 `scripts/`，以 Python 脚本为主。
- 不要把长 API 文档、迁移过程、历史背景或维护者解释写进 `SKILL.md`。
- 不要新增 Rust crate、预编译二进制、`cli/`、`dist/` 或 bundle 脚本。

## OpenClaw Skill 约定

- 每个 skill 目录至少包含 `SKILL.md`。
- `metadata` 必须保持为单行 JSON。
- 新建入口前对照 [OpenClaw 包规范](docs/OPENCLAW-SKILL.md) 第 2、6、9 节。用任务和产物命名，升级已有入口时保留稳定标识。
- `description` 用第三人称说明能力、产物和触发情形。与近邻技能对读，用真实的输入、目标或服务区别路由。把参数清单、内部检查步骤留给正文与参考页。
- `homepage` 优先指向 `my-skills` 仓库内对应目录。
- `metadata.openclaw` 只使用 OpenClaw 当前实际支持的字段，例如：
  - `skillKey`
  - `emoji`
  - `homepage`
  - `os`
  - `always`
  - `primaryEnv`
  - `requires.bins`
  - `requires.anyBins`
  - `requires.env`
  - `requires.config`
  - `install`
- Python 依赖优先通过 `metadata.openclaw.install` 的 `uv` installer 声明。
- 运行命令使用 `{baseDir}` 引用当前 skill 目录。

## Skill 文案与规则写法

- 使用渐进式披露：`description` 简洁直接，只说明能力和使用场景；`SKILL.md` 保留最小执行步骤和关键边界；配置、参数、输出字段和故障处理放到按需读取的 `references/`，不在多处重复。
- 文案用短句和常用词，直接写动作与结果，让运行时 agent 容易读懂；避免口号、空泛修饰、模板化套话和“AI 味”表达。
- Skill 的消费对象是运行时 agent，不是 skill 作者、维护者或人工读者。
- 文档、示例、提示词和测试 fixture 不得写入暴露操作系统或用户名的本机绝对路径；使用 `$HOME`、`<repo-root>`、`<workspace>` 或 `{baseDir}` 等可移植占位符。此规则依靠编辑时审查，不要为它新增广泛的正则扫描或低 ROI verifier。
- 规则写成动作、顺序、范围、字段、边界、失败报告和输出格式。
- 不要把作者维护决策写成 agent 行为。
- 规则型 info-track skill 不要规定具体搜索引擎、provider、fallback 工具、抓取绕路、重试顺序或查询写法。
- 按实际执行环境提供可运行命令、依赖和失败恢复。优先复用 Python 封装。需要平台 SDK 或原生模块时，写明何时需要对应工具链。
- 固定来源默认可信时，把它写成 agent 边界，不写成来源质量评估。
- 时间窗口类规则要写成硬边界。
- 输出格式规则要写成结构要求，不要让模型自己推断格式。

## 验证约定

新增技能先用真实请求检查命中、易混淆和不应触发的案例。验证最短执行链和一个失败分支。将静态检查、实际执行和成品验收分别报告。只改文案时按具体歧义收窄修改范围，保留上游快照。

按改动范围选择最小可行验证：

- 通用 skill 文案或 metadata 改动：运行 `bash scripts/verify-repo.sh`
- Ark skills 改动：运行 `bash scripts/verify-repo.sh` 和 `bash scripts/verify-ark-skills.sh`
- `product-demo-video` 改动运行仓库基础检查与 `python3 -B scripts/tests/test_product_demo_video.py`。改动录制或交付链路时另用独立工作区验证真实原片、时间轴和成片。
- `my-knowledge-wiki` 改动：运行 `bash scripts/verify-repo.sh` 和 `bash scripts/verify-my-knowledge-wiki.sh`
- `guizang-ppt-skill` 改动：运行 `bash scripts/verify-repo.sh` 和 `bash scripts/verify-guizang-ppt-skill.sh`；涉及布局或模板视觉时加 `--visual`
- `ppt-master` 改动：使用 `~/Documents/hermes-workspace` 下由 `uv` 管理的 venv，通过 `PYTHON_BIN=~/Documents/hermes-workspace/.venv/bin/python bash scripts/verify-ppt-master.sh` 运行专项验证
- 其他 Python 脚本改动：运行 `bash scripts/verify-repo.sh`，必要时再运行对应脚本 `--help` 或组件专项测试
- Hermes 插件改动：至少运行 Python 编译检查；涉及安装/config 时再按插件 README 做本地命令验证
- 依赖真实外部凭证、真实浏览器登录态或联网服务时，当前环境无法完整验证要明确说明只做了静态检查

## 提交修改时的注意点

- 不要只改实现而忘记同步 `SKILL.md` 的命令示例、metadata、description 和 homepage。
- 不要在 skill 说明里引用不存在的脚本、二进制或旧路径。
- 不要把 README 放进 skill 目录。
- 任何新增必填环境变量，都要同步写进对应 skill 的 `metadata.openclaw.requires.env` 或正文兼容说明。
- 本仓库修改默认先给用户看 diff/summary；没有用户明确批准，不要 commit 或 push。
