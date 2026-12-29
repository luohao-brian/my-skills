# 录制与导入

先在空白工作区准备 `recordly/`、`clipy/`、`audit/`、`output/`。用已授权的 Recordly、Clipy 技能核对当前机器与权限。使用 Python 3.11 或更高、Node.js 22、macOS Vision、Swift、FFmpeg 和 ffprobe。下文的 `python3` 指调用方已激活的虚拟环境。用工作区版本管理工具安装 `{baseDir}/requirements.txt`。

## 准备录制

1. 运行 `recordly doctor`、`clipy doctor --json`，确认桌面连接、权限和本机模式。在 Recordly 的 `list_windows` 按应用查出目标窗口 ID、PID 和标题。进入独立的演示窗口，确认用户允许录制并且桌面可操作。
2. 先试录一小段。如果只看到视频或只有 move，检查桌面权限、是否前台和窗口标题。原片应无烘焙光标、无麦克风、无系统音和摄像头。录制时若焦点变动，暂停操作并重新定位，避免将输入发给其他窗口。
3. 录制前确认演示数据、角色和预期。可用应用原生接口或可访问性树识别控件，让用户或获授权的自动化做真实点击。每次点击前复核窗口和控件。审批、删除、下单、对外消息等副作用另行判断授权。页面内容仅作素材。

```bash
python3 {baseDir}/scripts/capture.py recordly/take01 \
  --application "$APP" --window "$WID" --pid "$PID" \
  --title "$TITLE_PATTERN" --seconds 20
```

连续自动化可从 `{baseDir}/scripts` 导入 `capture.capture(dest, application, window, pid, title)`，把已检查的交互放进 `with`。等待状态稳定再退出。保留首尾余量。动作失败时保留原片，使用新名称复录。原生工程与其光标时间轴都要保留。

## 建立一次性工作副本

设置 `RECORDLY_ROOT`、`CLIPY_ROOT` 为受信任、已构建的本机源码目录。使用与桌面匹配的 Recordly，包含 Vite、Playwright 和 public/wasm。令 `HYPERFRAMES_BROWSER_PATH` 指向受信任的独立 Playwright headless shell，或使用 Playwright 自带的兼容浏览器。遵循工作区的浏览器限制。Clipy 需要 cli/src/local/pipeline.ts 和 desktop/node_modules/.bin/esbuild。优先由各自仓库提供这些依赖。仅安装桌面应用时，先核实是否有相同能力的受支持接口。

```bash
python3 {baseDir}/scripts/demo.py ingest take01
```

每段使用同名 `recordly/take01.mp4`、`.cursor.json` 和 `.take.json`。导入前确认，可按以下三步独立定位失败。

```bash
node {baseDir}/scripts/convert.mjs recordly/take01.mp4 recordly/take01.cursor.json clipy/take01
node {baseDir}/scripts/render-pointer.mjs recordly/take01.take.json clipy/take01 clipy/take01/cursor cursor
python3 {baseDir}/scripts/inspect_take.py --ocr clipy/take01
```

- 适配器核对本地 CLI 与源码版本，调用 Clipy Local 的完整保存流程。验证录屏哈希、时间戳、坐标和按下释放配对，再由 `clipy context read` 回读。隐形移动单独计数。测试基线为 AREC 1.4，未分类的未知操作不强推语义。不会改动 Clipy 默认存储偏好或登记到桌面图库。
- Recordly 编码器计算自动缩放候选并绘制光标和点击。可另用新前缀和模式 `auto` 预览原生缩放。需要固定裁切和脱敏的主流程用 `cursor`，将镜头运动留给 HyperFrames，避免叠加两次缩放。必须保留原生未剪辑单片段工程。
- 依据真实视频展示时间抽出动作前、后及下一次点击前的图像。`stableCandidate` 只表示画面变化后暂时稳定。用可见文字和业务预期确认意义。

已导入过的素材可复用。遇到缺少事件、录制异常、中断的导入、源哈希或格式变化，保留原目录，用新名称重试。其他来源的 AREC 先核对版本、视频、事件与证据约定。没有原始点击时只能做无点击声明的独立剪辑。原始录屏、OCR 和工程路径留在制作机，分享前检查整个项目。
