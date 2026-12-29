# 视觉验收

适用于由 draft --write 生成的工程。在独立、尚未配音构建的项目内运行。

```bash
python3 {baseDir}/scripts/demo.py verify-visual --hf "$HF" --refine
python3 {baseDir}/scripts/demo.py build --tts "$TTS_SCRIPT"
python3 {baseDir}/scripts/demo.py render --hf "$HF" output/demo.mp4
python3 {baseDir}/scripts/demo.py verify-visual output/demo.mp4
```

按工作区要求选择 HyperFrames 启动器。第一步按估时生成静音工程，读取真实 4K 截帧。若特写丢失关键文字，--refine 可撤销推近、改为单一划词。跟随镜头丢失证据时恢复整窗。两种处理都只重试一次，隐私告警不通过换构图自动放行。首轮报告保留在各自的试映目录中。失败查阅 audit/proof-review.json 和对应目录。build 后需重新试映时使用独立工作副本，保护已构建工程。

末步重新解码编码文件。产品证据只认 UI 区域，标题、字幕分开查，表格检查同一行。输出 audit/encoded-review.json。OCR 误差先读实际像素，不得自动更改数字或否定词。点错回执、错选对象、遮挡、证据不全应改稿重试或补录。实际配音后重查源时间区间、关键数据、点击与音效。

对于已通过编码后检查的交互镜头，继续执行[动态回看](motion-review.md)。单帧不能证明运动连续或音频同步。

采样无法覆盖全部动态隐私、金额语义、品牌和音画质量。始终检查首尾、点击前后、动态峰值、过渡、字幕底板、边缘裁切和各处水印。涉及真实执行要独立核对回执。隐私或授权未解决时阻断外发。按交付文档区分技术样片与品牌终审。
