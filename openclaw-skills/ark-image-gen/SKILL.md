---
name: ark-image-gen
description: 使用 Ark Agent Plan（默认）或 Ark API 的 Seedream 生成本地图片。适用于文生图、参考图生图、图像编辑，以及用 Seedream 5.5 生成透明 PNG 或拆分图层。
homepage: https://github.com/luohao-brian/my-skills/tree/main/openclaw-skills/ark-image-gen
metadata: {"openclaw":{"skillKey":"ark-image-gen","emoji":"🎨","homepage":"https://github.com/luohao-brian/my-skills/tree/main/openclaw-skills/ark-image-gen","requires":{"bins":["uv"],"anyBins":["python3","python"]},"primaryEnv":"ARK_AGENT_PLAN_API_KEY","install":[{"id":"python-deps","kind":"uv","package":"requests>=2.32,<3"}]}}
---

# Ark Image Generation

通过 Ark 调用 Seedream，并将生成结果保存到本地。

## Optional Reads

- 用户只给出简单想法、需要编写或优化提示词时，读取
  [references/prompt-design.md](references/prompt-design.md)。用户已经提供可直接提交的完整提示词时原样使用。
- 选择模型、尺寸、组图、透明背景或图层拆分时，读取
  [references/ark-image-gen.md](references/ark-image-gen.md)。
- 只有需要精确参数时才运行 `scripts/volc_image_gen.py --help`。

## Command

```bash
uv run --no-project --with 'requests>=2.32,<3' python3 {baseDir}/scripts/volc_image_gen.py "一只可爱的小狗坐在草地上，抬头看向镜头，周围是自然的户外环境。" --aspect-ratio 1:1 --resolution 2K
```

With a reference image:

```bash
uv run --no-project --with 'requests>=2.32,<3' python3 {baseDir}/scripts/volc_image_gen.py "保留主体，改成水彩风格" --image ./input.png
```

Multiple outputs with the Ark API Lite model:

```bash
uv run --no-project --with 'requests>=2.32,<3' python3 {baseDir}/scripts/volc_image_gen.py "生成三张连贯组图，使用同一只小狗，分别表现坐下、奔跑和趴着休息，保持角色形象和画面风格一致。" --backend ark-api --max-images 3
```

用 Seedream 5.5 生成透明图片或拆分图层。

```bash
uv run --no-project --with 'requests>=2.32,<3' python3 {baseDir}/scripts/volc_image_gen.py "一片翠绿色的叶子贴纸，背景透明" --model seedream-5.5 --background transparent
uv run --no-project --with 'requests>=2.32,<3' python3 {baseDir}/scripts/volc_image_gen.py --model seedream-5.5 --image ./poster.png --layer-decomposition --max-images 4 --text-recognition
```

## Contract

1. Agent Plan is the default. Map explicit user wording `ARK-API` or `方舟 API` to `--backend ark-api`; map `ARK-AGENT-PLAN` or `方舟 Agent Plan` to `--backend ark-agent-plan`. Never switch or retry across backends automatically.
2. Compile an incomplete user request before calling the script. Preserve explicit user details. Add only the missing subject behavior and environment needed to make the request executable; add style, color, lighting, composition, use, or visible text only when the user specifies them. Pass the compiled text as the positional prompt.
3. Use `--aspect-ratio` and `--resolution` for dimensions. Repeat `--image` in input order. For coordinated multi-image output use Ark API Lite and set the maximum with `--max-images`.
4. Use `--model seedream-5.5` when the user requests 5.5, native transparency or rich-text OCR. This selects the model ID for the chosen backend. For a transparent image pass `--background transparent` with PNG output and check the returned `images[].background`.
5. For layer decomposition pass one `--image` and `--layer-decomposition`. Seedream 5.5 accepts `--max-images` from 2 to 100 including the base, and `--text-recognition` for rich-text OCR. Return `layers_path` together with the base and layer files when present.
6. Reference images use HTTP(S) URL or image Base64. A local image is encoded as Base64. Ark Files API `file_id` is not an image-generation URL and must not be placed in `--image`; use `ark-file` only for a separate `ark-vision` analysis step.
7. Expect stdout JSON with `success`, `backend`, `images`, `local_path`, `remote_url`, `model`, `count`, `aspect_ratio`, `resolution`, `size`, `usage`, and `request_id`. A response with no downloaded local image is a failed call.
