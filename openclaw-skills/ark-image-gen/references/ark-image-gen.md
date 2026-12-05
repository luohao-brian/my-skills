# Ark 图片生成参数

## 后端与模型

| `--backend` | 凭证 | Endpoint | 默认模型 |
| --- | --- | --- | --- |
| `ark-agent-plan` | `ARK_AGENT_PLAN_API_KEY` | `https://ark.cn-beijing.volces.com/api/plan/v3/images/generations` | `doubao-seedream-5-0-pro` |
| `ark-api` | `ARK_API_KEY` | `https://ark.cn-beijing.volces.com/api/v3/images/generations` | `doubao-seedream-5-0-260128` |

用 `--model seedream-5.5` 选择当前后端的 Seedream 5.5。Agent Plan 发送 `doubao-seedream-5.5`，Ark API 发送 `doubao-seedream-5-5-261028`。也可为所选后端传入对应的原生 ID。

Agent Plan 另提供 `doubao-seedream-5.0-flash`。Ark API 另提供 `doubao-seedream-5-0-pro-260628` 和 `doubao-seedream-5-0-flash-260915`。请求失败时保留已选后端。

[图片生成 API](https://console.volcengine.com/ark/region:cn-beijing/docs/image-generation-api) · [Seedream 5.5 教程](https://console.volcengine.com/ark/region:cn-beijing/docs/seedream-5-5) · [Agent Plan 视觉模型](https://console.volcengine.com/ark/region:cn-beijing/docs/agent-plan-personal-visual-models)

## 普通生图

```bash
uv run --no-project --with 'requests>=2.32,<3' python3 {baseDir}/scripts/volc_image_gen.py "极简产品海报，画面中央放置一只白色陶瓷杯。" --aspect-ratio 1:1 --resolution 2K
uv run --no-project --with 'requests>=2.32,<3' python3 {baseDir}/scripts/volc_image_gen.py "生成三张连贯的城市晨景，保持地点和风格一致。" --backend ark-api --max-images 3
uv run --no-project --with 'requests>=2.32,<3' python3 {baseDir}/scripts/volc_image_gen.py "单张精细产品图" --backend ark-api --model doubao-seedream-5-0-pro-260628 --resolution 1.5K
uv run --no-project --with 'requests>=2.32,<3' python3 {baseDir}/scripts/volc_image_gen.py "一个绿色叶片贴纸，轮廓外完全透明" --model seedream-5.5 --background transparent --output ./leaf.png
```

### 尺寸

- Lite（仅 Ark API）：`2K`、`3K`、`4K`。
- Seedream 5.5、5.0 Pro 和 Flash 的档位为 `1K`、`1.5K`、`2K`，默认 `2K`。
- `--aspect-ratio` 支持 `1:1`、`3:4`、`4:3`、`3:2`、`2:3`、`16:9`、`9:16`、`21:9`。脚本将比例补入提示词，并把分辨率档位原样传给 `size`。
- 用 `--size WIDTHxHEIGHT` 指定像素尺寸。5.5 和 5.0 Pro / Flash 的宽高比范围为 1:16 到 16:1，总像素下限为 921600。5.5 在方舟 API 的上限为 8294400，例如 `3840x2160`。5.5 在 Agent Plan 的上限为 4624220，5.0 Pro / Flash 在两条后端也使用这一上限。

### 组图

- 使用 Ark API Lite 生成组图。Seedream 5.5、5.0 Pro 和 Flash 的普通生成每次输出一张。
- 用 `--max-images` 设置最多返回数量，并在提示词中写明实际需要的数量与各图内容。
- 参考图数量与最多输出数量之和不得超过 15；参考图最多 14 张。
- `--count` 仅作为旧命令兼容别名。

`--web-search` 只用于 Ark API 的 Lite。`--output-format` 支持 `png`、`jpeg`；`--response-format` 支持 `url`、`b64_json`。

Seedream 5.5 普通生图支持 `--background auto`、`opaque`、`transparent`。原生透明图用 `--background transparent --output-format png`，适用于文生图及参考图生图。回执的 `images[].background` 记录服务返回的实际透明度。

## 参考图

Seedream 的 `image` 字段接受 HTTP(S) URL 或图片 Base64。本地路径由脚本转换成 data URL。官方图片生成 schema 不接受 Files API `file_id`，Files API 也不返回公开 URL，因此脚本会明确拒绝 `file-...`。如果工作流需要先分析参考图，使用 `ark-file` 配合 `ark-vision`，再把原始 URL 或本地图片传给生成接口。

`--image` 接受本地路径、HTTP(S) URL 或 Data URL。多图按提示词中的“图一、图二……”顺序重复传入：

```bash
uv run --no-project --with 'requests>=2.32,<3' python3 {baseDir}/scripts/volc_image_gen.py "保留图一的主体外形，采用图二的水彩风格。" --image ./subject.png --image ./style.png
```

## 图层拆分

Seedream 5.5 从一张 PNG 或 JPEG 拆出底图和图层。

```bash
uv run --no-project --with 'requests>=2.32,<3' python3 {baseDir}/scripts/volc_image_gen.py --model seedream-5.5 \
  --image ./poster.png --layer-decomposition --max-images 4 --text-recognition --output ./poster-base.png
```

`--text-recognition` 和 `--max-images` 写入 `layer_decomposition_options`。

```json
{
  "model": "doubao-seedream-5.5",
  "image": "data:image/png;base64,...",
  "layer_decomposition": true,
  "layer_decomposition_options": {"max_images": 4, "text_recognition": true},
  "size": "auto"
}
```

- `prompt` 可省略，模型自动拆分主要元素。指定对象时使用自然语言或 `<bbox>`。
- `size` 采用 `1K`、`1.5K`、`2K` 或 `auto`，默认按输入宽高比自动适配。
- 5.5 的 `--max-images` 是包含底图的上限，范围 2–100，服务默认 30。`--text-recognition` 为可识别的规整文字图层附上文字、位置和样式。
- 用 `--output-format` 控制底图格式。各图层按服务返回的 PNG 保存。5.5 的 `layers_path` 指向与底图同目录的 JSON，含图片相对路径、`z_index`、`bounding_box`、`name`、`description` 和返回的 OCR。底图的 `z_index` 为 0。
- 5.0 Pro / Flash 也接受单张图进行拆分，使用服务固定的图层上限。

## 输出

未指定 `--output` 时，图片保存到 `$HOME/Documents/hermes-workspace/images`。stdout JSON 包含首张图片路径、全部图片数组、实际返回尺寸、`usage` 和 `request_id`。5.5 的底图和图层全部下载成功后再落盘。分层 JSON 保存失败时，回执通过 `warnings` 报告，并返回已保存的图片路径。

用 `--dry-run` 只校验并查看请求，不调用 API；本地图片内容会显示为 `<local-image-data>`。
