# 构建、复审与交付

## 准备独立工程

1. 新建专用工作区。激活 Python 3.11+ 虚拟环境，安装 `uv pip install -r {baseDir}/requirements.txt`。使用同一环境安装 ark-tts 的依赖。通过当前 ark-tts 支持的方式设置凭据，套餐模式使用 `ARK_AGENT_PLAN_API_KEY`。令 `TTS_SCRIPT` 为该技能的 `scripts/volc_tts.py` 绝对路径。
2. 令 `HF` 为已验证的 HyperFrames 可执行文件或本地 CLI 启动器，按 HyperFrames 技能确认版本、遥测偏好和浏览器。使用 `"$HF" doctor` 检查环境。模板验证版本为 0.10.46。在工作区运行 `"$HF" init showcase --skip-skills --skill=hyperframes`，名称与配置一致。为设计写入 `SPEC.md`。只使用新建工程，构建会重写入口、同名合成与音轨，人工改动先备份。
3. 将获准素材放到 `showcase/assets/`。中文标题、字幕字体分别命名 `title.ttf`、`caption.ttf`。英文使用 `ByteSans-Regular.ttf`、`ByteSans-Medium.ttf`、`ByteSans-Bold.ttf`。准备两幅官方背景取样 `day.png`、`noon.png` 和可信的本地 `gsap.min.js`。传播版还需要与 `outro` 时长相符的 `brand.mp4`。字体、商标、配乐及页面原片由制作方提供，不在技能中分发。

## 执行与修订

```bash
python3 {baseDir}/scripts/demo.py plan
python3 {baseDir}/scripts/demo.py build --tts "$TTS_SCRIPT"
cd showcase
"$HF" check --json
"$HF" snapshot --review --output ../frames/review
cd ..
```

- `plan` 在本地检查实录并按文案长度估算镜头时长。`build` 首次或改变配音稿、音色、语速时调用 Ark TTS，返回文本与分句需对齐。仅调整裁切和版式可复用缓存。生成的字幕时间包含滤镜变速与前置静音的换算，逐字映射是估计值。若配音长度不合适，优先重写。每句只用一个句末标点，读稿中用完整数字读法。
- 看 `STORYBOARD.md`、`captions.srt` 和三组图。先检查边缘、首帧、关键点击、隐私和手机阅读，再听音画节奏。在 Studio 里检查独立场景和旁白、音乐、音效三条轨道。若修改了工程，先保存差异并回填到配置或模板，重新生成和复核。每次使用新的成片名。
- 合成阶段把原始媒体按取证区域裁好再放入工程。按需查看 `audit/timing.json` 的字词帧、`audit/plan.json` 的点击帧、`audit/master.wav` 及 `audit/mix.json`。不同案例必须使用独立工作区。

```bash
python3 {baseDir}/scripts/demo.py render --hf "$HF" output/demo.mp4
python3 {baseDir}/scripts/demo.py check output/demo.mp4
"$HF" audio output/demo.mp4 --json
```

## 验收

- `render` 验证构建摘要、运行 HyperFrames 检查，在有足够空间的本机导出 ProRes HQ，再使用 macOS VideoToolbox 和 FFmpeg 编码 HEVC Main 10 / AAC。中间文件在 `audit/`，长片预留充足磁盘。分享时可另转 H.264 1080p。Studio 预览走项目目录，避免把未内嵌字体和媒体的 HTML 单独转发。
- `check` 校验 4K、30 fps、帧数、音视频时长、48 kHz AAC。另核对编码文件的第一帧、末帧、所有点击前后、金额、字幕、敏感信息、黑帧及音频波形偏移。成片有效性和素材授权须分别判断。
- V5.0 基础规范第 8 节指定 3840 × 2160、30 fps、MP4，正式流程指定 AfterCodecs.mp4 与配图中的深度和参数。上述替代编码属于技术样片。需要正式送审时移交已核准的中间文件、音轨与工程，按原规范在指定环境输出、检查。编码尺寸相符不能证明通过品牌审查。
- 交付最小化。保留可播放视频、字幕、分镜和验收证据。需工程时另做只含引用素材的本地包。不要把原始会话、密钥、OCR、缓存、用户路径或无权分发的品牌文件发给第三方。
