# my-skills

这里放自维护的 skill、Hermes 插件，以及当前使用的上游 skill 清单。

当前环境共使用 **63 个 skill**：

| 来源 | 数量 | 维护方式 |
| --- | ---: | --- |
| 直接使用上游 | 41 | 随对应 CLI 或从上游仓库安装，本仓库不保存副本或锁定版本 |
| 本地维护版本 | 22 | 交付源码位于本仓库，由本仓库校验和发布 |

分类以实际交付的 skill 为准。入口、运行时适配、服务提供方、文档或资源有本地改动，就列入“本地维护版本”；直接安装上游发布包的 skill 列入“直接使用上游”。直接使用上游时跟随安装来源的更新，不在本仓库记录固定 tag、commit 或复制一份源码。

## 直接使用上游的 skill（41）

OpenCLI、Office CLI、Lark CLI 和 HyperFrames 会在安装 CLI 时一并安装，仓库地址见分组标题。Archify、AL Site 和 AL Sandbox 单独安装，仓库地址见名称链接。本仓库不保存这些 skill 的副本，也不为其锁定上游版本；实际安装版本由对应 CLI 或上游安装渠道管理。

### [OpenCLI](https://github.com/jackwener/opencli)（随 CLI 安装，5；上游已移除 sitemap 类 skill）

- `opencli-usage`
- `smart-search`
- `opencli-browser`
- `opencli-adapter-author`
- `opencli-autofix`

### [Office CLI](https://github.com/iOfficeAI/OfficeCLI)（随 CLI 安装，1）

- `officecli`

### [Lark CLI](https://github.com/larksuite/cli)（随 CLI 安装，25）

会议、妙记和会中机器人统一使用 `lark-meeting`。

- `lark-approval`
- `lark-apps`
- `lark-attendance`
- `lark-base`
- `lark-calendar`
- `lark-contact`
- `lark-doc`
- `lark-drive`
- `lark-event`
- `lark-im`
- `lark-mail`
- `lark-markdown`
- `lark-meeting`
- `lark-note`
- `lark-okr`
- `lark-openapi-explorer`
- `lark-shared`
- `lark-sheets`
- `lark-skill-maker`
- `lark-slides`
- `lark-task`
- `lark-whiteboard`
- `lark-wiki`
- `lark-workflow-meeting-summary`
- `lark-workflow-standup-report`

### 架构图（1）

- [`archify`](https://github.com/tt-a1i/archify)

### [HyperFrames](https://github.com/heygen-com/hyperframes)（随 CLI 安装，7）

- `hyperframes`
- `hyperframes-cli`
- `hyperframes-registry`
- `media-use`
- `remotion-to-hyperframes`
- `slideshow`
- `figma`

### AL Site 与 Sandbox（2）

- [`al-site`](https://github.com/2B-AL/al-site-skill)
- [`al-sandbox`](https://github.com/2B-AL/al-sandbox-skill)

## 本地维护的 skill（22）

以下目录是部署输入。功能、依赖声明、运行时适配和验证规则都随本仓库版本发布。

### AI 信息追踪（4）

| Skill | 源码 | 用途 |
| --- | --- | --- |
| `ai-community-pulse` | [`info-track/ai-community-pulse/`](info-track/ai-community-pulse/) | AI 社区与生态热点日报 |
| `ai-labs-tracker` | [`info-track/ai-labs-tracker/`](info-track/ai-labs-tracker/) | AI 厂商产品、API、工程与研究动态 |
| `ai-news` | [`info-track/ai-news/`](info-track/ai-news/) | 中文 AI 新闻简报 |
| `ai-oss-models` | [`info-track/ai-oss-models/`](info-track/ai-oss-models/) | 开放模型、数据集与本地部署动态 |

### Ark（9）

| Skill | 源码 | 用途 |
| --- | --- | --- |
| `ark-search` | [`openclaw-skills/ark-search/`](openclaw-skills/ark-search/) | 网页和图片搜索 |
| `ark-data-pro` | [`openclaw-skills/ark-data-pro/`](openclaw-skills/ark-data-pro/) | 金融、企业和学术专业数据查询 |
| `ark-file` | [`openclaw-skills/ark-file/`](openclaw-skills/ark-file/) | 多模态文件上传、查询、等待和删除 |
| `ark-image-gen` | [`openclaw-skills/ark-image-gen/`](openclaw-skills/ark-image-gen/) | Seedream 图片生成、5.5 原生透明图和图层拆分 |
| `ark-video-gen` | [`openclaw-skills/ark-video-gen/`](openclaw-skills/ark-video-gen/) | Seedance 视频生成 |
| `ark-tts` | [`openclaw-skills/ark-tts/`](openclaw-skills/ark-tts/) | 普通话和英语语音合成 |
| `ark-stt` | [`openclaw-skills/ark-stt/`](openclaw-skills/ark-stt/) | 普通话和英语转写 |
| `ark-seed-audio` | [`openclaw-skills/ark-seed-audio/`](openclaw-skills/ark-seed-audio/) | Seed Audio 1.5 音频生成、音频分轨与中英视频翻配 |
| `ark-vision` | [`openclaw-skills/ark-vision/`](openclaw-skills/ark-vision/) | 图片与视频理解 |

### 设计与演示（6）

| Skill | 源码 | 维护方式 |
| --- | --- | --- |
| `popular-web-designs` | [`openclaw-skills/popular-web-designs/`](openclaw-skills/popular-web-designs/) | 本地模板库 |
| `guizang-ppt-skill` | [`openclaw-skills/guizang-ppt-skill/`](openclaw-skills/guizang-ppt-skill/) | 本地实现 |
| `ppt-master` | [`openclaw-skills/ppt-master/`](openclaw-skills/ppt-master/) | 固定上游发布版本，加确定性打包转换、运行时覆盖层和少量补丁 |
| `baoyu-article-illustrator` | [`openclaw-skills/baoyu-article-illustrator/`](openclaw-skills/baoyu-article-illustrator/) | 固定上游快照，加本地入口与渐进式加载封装 |
| `baoyu-infographic` | [`openclaw-skills/baoyu-infographic/`](openclaw-skills/baoyu-infographic/) | 固定上游快照，加本地入口与渐进式加载封装 |
| `diagram-design` | [`openclaw-skills/diagram-design/`](openclaw-skills/diagram-design/) | 固定上游快照，加本地入口与渐进式加载封装 |

### 个人知识库（1）

| Skill | 源码 | 用途 |
| --- | --- | --- |
| `my-knowledge-wiki` | [`openclaw-skills/my-knowledge-wiki/`](openclaw-skills/my-knowledge-wiki/) | 查询个人 Knowledge 服务中的文章、Ontology、证据图谱和带来源回答 |

### 文件分享（1）

| Skill | 源码 | 用途 |
| --- | --- | --- |
| `oss-image-bed` | [`openclaw-skills/oss-image-bed/`](openclaw-skills/oss-image-bed/) | 上传文件到阿里云 OSS 或火山 TOS，生成临时链接并自动清理 |

### Cowork 改进（1）

| Skill | 源码 | 用途 |
| --- | --- | --- |
| `cowork-improve` | [`openclaw-skills/cowork-improve/`](openclaw-skills/cowork-improve/) | 通过个人 gh 身份查询工单、发现问题、提交修复和复验。只安装到控制端和 Hermes，参评客户端不安装 |

## 不在 63 个标准部署项中的组件

以下组件按需使用，默认部署清单保持不变。

| 组件 | 路径 | 说明 |
| --- | --- | --- |
| `product-demo-video` | [`openclaw-skills/product-demo-video/`](openclaw-skills/product-demo-video/) | 默认在本机录制和制作。用户明确指定云桌面时可取回 Recordly 实录，在 Mac 上用 Clipy Local、Ark TTS 和 HyperFrames 完成制作 |
| `volc-search` | [`openclaw-skills/volc-search/`](openclaw-skills/volc-search/) | 火山引擎 WebSearch 的独立实现 |
| `hermes-ark-plugin` | [`hermes-plugins/hermes-ark-plugin/`](hermes-plugins/hermes-ark-plugin/) | Hermes Ark 多模态 provider 插件，不是 skill |
| `agent-browser-clawdbot` | 无（历史 clawhub 安装，现已无自动安装来源） | agent-browser 封装 skill，保留在运行时目录 |

### 公共技能发布

从已安装并核对过的公共目录运行 `python3 -B scripts/stage-public-skills.py <新目录>`。脚本排除控制端 cowork-improve，按其余 62 项及 5 个扩展项生成独立目录，扩展项为 agent-browser、ark-cua、reverse-engineer-anything、ui-ux-pro-max 和 volc-search。OfficeCLI 在发布时补齐命令依赖。发布前核对文件和依赖，保持源目录与目标端的 OfficeCLI 声明一致。

发布脚本为 `ark-cua` 的发布副本设置[云桌面触发条件](docs/OPENCLAW-SKILL.md#6-渐进式加载)。默认使用本机工具，只有用户明确指定本次使用云桌面时才调用 CUA。原安装目录保持不变。

每个宿主账号通过 `~/.agents/skills` 只读访问同一份发布目录。保留目标机自己的环境配置，单独安装所需 CLI。方舟管理工具和桌面应用技能留在本机。Claude 的账户缓存独立管理。

## 仓库结构

```text
info-track/                 AI 信息追踪 skills
openclaw-skills/            本地维护的 OpenClaw skills
hermes-plugins/             Hermes 插件
docs/                       本仓库的 skill 包规范
scripts/                    同步与验证脚本
```

每个 skill 以 `SKILL.md` 为入口。详细规则放在 `references/`，可复用资源放在 `templates/`，确定性实现放在 `scripts/`。完整包格式见 [`docs/OPENCLAW-SKILL.md`](docs/OPENCLAW-SKILL.md)。

## 上游同步

### Baoyu 与 Diagram Design

三个上游派生 skill 使用各自的 `UPSTREAM.json` 固定仓库、commit、源码路径和版本。`upstream/` 保存未修改的快照，`references/upstream-sections/` 由上游 `SKILL.md` 机械生成。

比较指定上游 ref：

```bash
python3 scripts/sync-vendored-skills.py all --ref <tag-or-commit>
```

确认差异后更新快照：

```bash
python3 scripts/sync-vendored-skills.py all --ref <tag-or-commit> --apply
```

### PPT Master

当前仓库交付的 PPT Master 含 OpenClaw 入口、运行时配置和 Ark Agent Plan TTS 适配，因此属于本地维护版本。`scripts/ppt_master_downstream/manifest.json` 记录重建该交付包所用的上游发布版本；发布目录由上游整树、确定性打包转换、附加覆盖层和小型补丁队列重新生成。直接使用上游发布包时，无需此 manifest，也不由本仓库锁定版本。

本地 diff 以最小化为目标：保留打包、调用方工作目录、运行时依赖和方舟 Agent Plan 接入适配；PPT 创作、字体转换、质量检查与导出流程沿用上游。新增本地改动前先确认上游是否已提供所需能力，避免维护第二套制作或验收规则。

检查当前发布目录是否可以由 manifest 完整重建：

```bash
python3 scripts/ppt_master_sync.py --check
```

重新生成本地发布目录：

```bash
python3 scripts/ppt_master_sync.py
```

## Python 依赖

仓库根目录只包含验证脚本的公共依赖。每个可执行 skill 的 `requirements.txt` 或 `SKILL.md` 中的 `metadata.openclaw.install` 才是该组件的依赖声明。

使用 `uv` 创建隔离环境，例如：

```bash
uv venv .venv
source .venv/bin/activate
uv pip install -r openclaw-skills/ppt-master/requirements.txt
```

不要把依赖安装到 skill 目录或系统 Python。

## 验证

所有改动先运行仓库基础检查：

```bash
bash scripts/verify-repo.sh
```

按改动范围追加专项检查：

```bash
bash scripts/verify-ark-skills.sh
bash scripts/verify-my-knowledge-wiki.sh
bash scripts/verify-guizang-ppt-skill.sh
bash scripts/verify-guizang-ppt-skill.sh --visual
PYTHON_BIN="$HOME/Documents/hermes-workspace/.venv/bin/python" bash scripts/verify-ppt-master.sh
```

基础检查覆盖 skill frontmatter、metadata JSON、仓库 JSON、Python/JavaScript/Shell 语法以及 `uv.lock` 一致性。专项检查负责组件行为。真实 API、浏览器、PowerPoint 和视觉结果需要在具备对应能力的运行环境中验证。
