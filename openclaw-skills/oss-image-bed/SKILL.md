---
name: oss-image-bed
description: 将单个本地文件上传到阿里云 OSS 或火山 TOS 并生成临时下载链接。适用于给应用、模型或其他智能体分享图片、HTML 或文档。对象由云端生命周期规则异步清理。
metadata: {"openclaw":{"skillKey":"oss-image-bed","emoji":"☁️","homepage":"https://github.com/luohao-brian/my-skills/tree/main/openclaw-skills/oss-image-bed","requires":{"bins":["oss-image-bed"]}}}
---

# OSS Image Bed

直接运行 `oss-image-bed upload`，每次上传一个文件。命令使用已配置的运行环境。请勿用系统 `python3` 直接执行脚本，系统环境可能缺少存储 SDK。

将 `--agent-name` 换成自己的名称。链接默认有效 1 小时，`--expires-in` 接受 1 到 86400 秒。

```bash
oss-image-bed upload ./image.png --agent-name researcher
oss-image-bed upload "./report draft.html" --agent-name writer --expires-in 7200
```

成功时将 JSON 中的完整签名链接 `url` 和过期时间 `expires_at` 交给调用方。失败时报告错误，不返回链接。为 HTML 配图或验证在线预览时，先读 [HTML 访问说明](references/html.md)。

并发 agent 只运行 `upload`。文件在 `image_bed_temp/` 下自动命名，满 1 天后由云端异步清理。命令找不到时先用 `command -v oss-image-bed` 检查 PATH。命令、依赖、凭据或清理规则缺失时，按 [配置说明](references/configuration.md) 排查，日常上传不修改桶配置。
