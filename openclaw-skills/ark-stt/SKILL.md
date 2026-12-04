---
name: ark-stt
description: 使用 Ark Agent Plan（默认）或豆包语音直连转写本地普通话、英语录音。适用于 16 kHz 录音转写、字幕初稿、会议音频和语音消息解析。
homepage: https://github.com/luohao-brian/my-skills/tree/main/openclaw-skills/ark-stt
metadata: {"openclaw":{"skillKey":"ark-stt","emoji":"🎧","homepage":"https://github.com/luohao-brian/my-skills/tree/main/openclaw-skills/ark-stt","requires":{"anyBins":["python3","python"]},"primaryEnv":"ARK_AGENT_PLAN_API_KEY","install":[{"id":"python-deps","kind":"uv","package":"websocket-client>=1.7,<2"}]}}
---

# Ark STT

Transcribe local Mandarin Chinese and English audio with Doubao ASR 2.0.

## Optional Reads

- Read [references/ark-stt.md](references/ark-stt.md) for backend details, audio constraints, or failures.
- Read `scripts/volc_stt.py --help` only when exact flags are needed.

## Command

```bash
uv run --no-project --with 'websocket-client>=1.7,<2' python3 {baseDir}/scripts/volc_stt.py ./audio.wav --language zh-CN
```

## Contract

1. Use Agent Plan by default. Map explicit user wording `ARK-API` or `方舟 API` to `--backend ark-api`; map `ARK-AGENT-PLAN` or `方舟 Agent Plan` to `--backend ark-agent-plan`. Never switch or retry across backends automatically. See [references/ark-stt.md](references/ark-stt.md) for credentials and endpoints.
2. Use `--language zh-CN` for Mandarin and `--language en-US` for English. If the language is unspecified, omit the flag to use the service default.
3. Pass a local 16 kHz audio file. The command above provides the WebSocket dependency. A Python environment with `websocket-client` installed can also run the script directly.
4. Read `transcript` and `duration_ms` from stdout JSON. Use `--raw` to save the final provider payload, including any returned utterance timings. Treat an empty transcript as a failed call.
