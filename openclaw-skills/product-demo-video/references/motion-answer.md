# 本地视觉评审结果

按 `requests.json` 的顺序逐镜观看。保留视频指纹、镜头编号和绑定值，填写实际模型名。每镜输出一条结果。以下为示意，不能直接用作验收。

```json
{
  "video": "<请求中的视频指纹>",
  "model": "<实际使用的模型>",
  "shots": [
    {
      "id": "open",
      "binding": "<本镜的绑定值>",
      "decision": {
        "pointer": "ok",
        "click": "ok",
        "zoom": "ok",
        "sync": "ok",
        "frame": 53,
        "reason": "点击前指针可见，右侧文件被点中后左侧出现正文。"
      }
    }
  ]
}
```

- `pointer` 选 ok、split、jerk 或 unclear。检查连续移动是否突然跳变，光标和额外标记是否分离。
- `click` 选 ok、wrong_target、obscured 或 unclear。检查目标、落点、波纹和结果。
- `zoom` 选 ok、rushed、lost_context 或 unclear。保持全景可以是正确选择。
- `sync` 选 ok、mismatch 或 unclear。核对实测时间和画面语义。静音影片不支持听感判断。
- `frame` 必须是该镜范围内的绝对帧号。`reason` 写可复核的画面依据，不提供命令和坐标。无法确认时使用 unclear。
