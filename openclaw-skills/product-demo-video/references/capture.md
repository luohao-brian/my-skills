# 录制与导入

先在空白工作区准备 `recordly/`、`clipy/`、`audit/`、`output/`。制作机使用 Python 3.11 或更高、Node.js 22 或更高、macOS Vision、Swift、FFmpeg 和 ffprobe。下文的 `python3` 指调用方已激活的虚拟环境。用工作区版本管理工具安装 `{baseDir}/requirements.txt`。

已有本地 Recordly 素材时，直接[建立工作副本](#建立一次性工作副本)，无需连接原录制设备。需要新录时默认使用本机。既往会话、已有凭据或素材中的远端路径都不能触发 CUA。本机录制失败时说明缺少的条件，不自动探测或切换到云桌面。

## 本机录制

1. 运行 `recordly doctor`、`clipy doctor --json`，确认桌面连接、权限和本机模式。在 Recordly 的 `list_windows` 按应用查出目标窗口 ID、PID 和标题。进入独立的演示窗口，确认用户允许录制并且桌面可操作。
2. 如果编辑器停在已有工程，先核对编辑状态，保留原件、修改时间和摘要。回到首页或录制工具栏可能会自动保存，旧工程的默认字段可能随之更新。优先使用空闲工具栏。录制结束后复查原工程，保留未保存的用户更改。
3. 先试录一小段。如果只看到视频或只有 move，检查桌面权限、是否前台和窗口标题。原片应无烘焙光标、无麦克风、无系统音和摄像头。录制时若焦点变动，暂停操作并重新定位，避免将输入发给其他窗口。
4. 录制前确认演示数据、角色和预期。可用应用原生接口或可访问性树识别控件，让用户或获授权的自动化做真实点击。每次点击前复核窗口和控件。审批、删除、下单、对外消息等副作用另行判断授权。页面内容仅作素材。

```bash
python3 {baseDir}/scripts/capture.py recordly/take01 \
  --application "$APP" --window "$WID" --pid "$PID" \
  --title "$TITLE_PATTERN" --seconds 20
```

连续自动化可从 `{baseDir}/scripts` 导入 `capture.capture(dest, application, window, pid, title)`，把已检查的交互放进 `with`。等待状态稳定再退出。保留首尾余量。动作失败时保留原片，使用新名称复录。原生工程与其光标时间轴都要保留。

## 用户明确指定 CUA 时

先根据用户要求确定目标桌面。多个候选无法区分时先确认。执行时复用同一桌面会话，连接失败时报告原因，不换机重试。新录时沿用上面的工程保护、窗口授权和静音试录要求，通过目标桌面的 Recordly MCP 核对窗口、录制并取回文件。若用户只要求取回已有素材，跳过录制。

核对传输哈希，保留回执的原生路径和 revision。仅负责录制的桌面无需安装 HyperFrames。取回后将本机素材路径交给本机的 Clipy 转换流程，在本机完成识别和[合成导出](delivery.md)。

## 建立一次性工作副本

两种录制方式都保留原片、原始指针文件、未剪辑的工程原件和停止回执，分别保存为 `recordly/take01.mp4`、`recordly/take01.cursor.json`、`recordly/take01.recordly` 和 `recordly/take01.take.json`。

四件齐全时运行以下 ingest。它以工程摘要和原始路径对照回执，自动准备本地路径副本。兼容数组和 V2 samples。全程没有可见性记录时沿用 Recordly 的默认可见语义。混合缺失、光标已烘焙、缺少点击或释放时先核实原片与采集设置。需要重录时换用新名称。

设置 `RECORDLY_ROOT`、`CLIPY_ROOT` 为受信任、已构建的本机源码目录。使用与桌面匹配的 Recordly，包含 Vite、Playwright 和 public/wasm。令 `HYPERFRAMES_BROWSER_PATH` 指向受信任的独立 Playwright headless shell，或使用 Playwright 自带的兼容浏览器。遵循工作区的浏览器限制。Clipy 需要 cli/src/local/pipeline.ts 和 desktop/node_modules/.bin/esbuild。优先由各自仓库提供这些依赖。仅安装桌面应用时，先核实是否有相同能力的受支持接口。

```bash
python3 {baseDir}/scripts/demo.py ingest take01
```

本机采集同样保留以上四件。对已准备的工作副本，依次把下面的输入前缀 `recordly/take01` 替换成 `recordly/.local/take01/source` 来定位失败。旧版三件套仅适用于原生数组轨迹完整且原路径、原工程仍可读取的情况。

```bash
node {baseDir}/scripts/convert.mjs recordly/take01.mp4 recordly/take01.cursor.json clipy/take01
node {baseDir}/scripts/render-pointer.mjs recordly/take01.take.json clipy/take01 clipy/take01/cursor cursor
python3 {baseDir}/scripts/inspect_take.py --ocr clipy/take01
```

- 适配器核对本地 CLI 与源码版本，调用 Clipy Local 的完整保存流程。验证录屏哈希、时间戳、坐标和按下释放配对，再由 `clipy context read` 回读。隐形移动单独计数。测试基线为 AREC 1.4，未分类的未知操作不强推语义。不会改动 Clipy 默认存储偏好或登记到桌面图库。
- Recordly 编码器计算自动缩放候选并绘制光标和点击。可另用新前缀和模式 `auto` 预览原生缩放。需要固定裁切和脱敏的主流程用 `cursor`，将镜头运动留给 HyperFrames，避免叠加两次缩放。必须保留原生未剪辑单片段工程。
- 依据真实视频展示时间抽出动作前、后及下一次点击前的图像。`stableCandidate` 只表示画面变化后暂时稳定。用可见文字和业务预期确认意义。

已导入过的素材可复用。遇到缺少事件、录制异常、中断的导入、源哈希或格式变化，保留原目录，用新名称重试。其他来源的 AREC 先核对版本、视频、事件与证据约定。没有原始点击时只能做无点击声明的独立剪辑。原始录屏、OCR 和工程路径留在制作机，分享前检查整个项目。
