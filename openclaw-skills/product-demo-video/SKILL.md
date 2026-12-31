---
name: product-demo-video
description: 把真实产品操作录屏制作成带解说、字幕和交互特写的产品演示视频。适用于录制软件功能、根据 Recordly 或 Clipy AREC 的操作证据自主编导与取景、用视觉模型回看成片并优化鼠标移动、点击、镜头缩放和音画同步，或按火山引擎 V5.0 交付可编辑的 HyperFrames 工程与 MP4。
metadata: {"openclaw":{"skillKey":"product-demo-video","emoji":"🎬","homepage":"https://github.com/luohao-brian/my-skills/tree/main/openclaw-skills/product-demo-video","os":["darwin"],"requires":{"bins":["ffmpeg","ffprobe","node","uv","swift","swiftc"],"anyBins":["python3","python"]},"install":[{"id":"python-deps","kind":"uv","package":"Pillow>=10"},{"id":"tts-http","kind":"uv","package":"requests>=2.32,<3"},{"id":"numeric","kind":"uv","package":"numpy>=1.26"},{"id":"signals","kind":"uv","package":"scipy>=1.11"},{"id":"loudness","kind":"uv","package":"pyloudnorm>=0.1.1"},{"id":"motion","kind":"uv","package":"opencv-python-headless>=4.13,<5"}]}}
---

# 制作产品演示视频

先明确观众看完能做的决定。用一次有结果的操作证明它，再改变一个条件，展示决定如何变化。短片优先讲清一项价值。

以本技能为入口时，逐步选择执行位置，默认在本机。只有用户明确要求本次使用 CUA 或指定云桌面执行某一步，才为该步骤查询或连接 CUA。调用 Recordly 或 Clipy 时，明确本步任务和执行位置。云端步骤复用已选的桌面会话，完成后由本技能决定下一步。仅指定云端录制时，取回素材后在本机制作。

只做录前自检时，调用所选桌面上应用的 `doctor` 和录制状态查询。报告连接、版本、录制器状态和试录前还需满足的条件，到此停止。用户要求选择录制目标或开始录制时，再列出窗口和采集源。

1. **定题**。写明产品及版本、受众、时长、交付渠道、可使用的数据。先写预期结果和反例。按[基础与品牌](references/v5-basics.md)选择首帧、安全区和片尾。将批准的素材放到工作区。
2. **实录**。已有本地 Recordly 素材直接导入，已验证的 AREC 从下一步开始。录制或导入前读[采集与转换](references/capture.md)。只用经授权的窗口，替换真实客户资料，保留原始文件。
3. **观察与编导**。有录屏、没有分镜时先读[操作证据](references/observe.md)，运行 `demo.py observe`。再按[自主编导](references/director.md)从实际画面判断亮点，生成符合[意图结构](templates/intent.schema.json)的 `intent.json`。不要提前填写故事或镜头坐标。
4. **取景与试映**。首次操作和跨栏交接先保留整窗，让观众看到指针从哪里移到哪里。按[取景与分镜](references/framing.md)运行 `demo.py draft --write`，按[界面与特写](references/v5-screen.md)和[视觉验收](references/visual-verification.md)实测，允许回退丢失证据的缩放。已有[人工项目](templates/project.example.json)可以直接使用[原有计划入口](references/plan.md)。模型发布、MG 或客户实拍另读[专项规范](references/v5-other.md)。
5. **配音和制作**。按[声音与字幕](references/v5-audio.md)写短句。用[构建与交付](references/delivery.md)在项目外层运行构建。检查分镜、切点、手机缩图和露出的字段。失败时修正源配置，再构建。
6. **验收**。自动生成的工程还需运行 `demo.py verify-visual 输出文件`。有真实操作时，继续按[动态回看](references/motion-review.md)运行 `demo.py review-motion`，用视觉模型与 AREC 复查成片，按需生成一版独立候选并复验。交付播放文件、可编辑工程和验证记录。说明输入是否模拟、服务是否真实、身份与授权范围、自动化环节和人工判断。只分享经审阅的成片与必要附件。

先用 `python3 {baseDir}/scripts/demo.py --help` 确认命令。每个任务使用独立工作区。切勿把录屏、密钥、原始识别结果或品牌包写进技能目录。

仅需配音时使用 ark-tts。用户单独要求 Recordly 或 Clipy 操作时，直接使用相应技能，由该技能选择执行位置。未录到成功状态时保留实际现象，重新取证或缩小结论。不得把合成 UI、点击坐标或模型生成的说明当作成功证据。
