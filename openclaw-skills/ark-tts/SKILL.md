---
name: ark-tts
description: 使用豆包语音合成 2.0（Agent Plan 或直连）或 3.0（直连）生成普通话、英语音频和字词时间轴。适用于播报、旁白和配音。
homepage: https://github.com/luohao-brian/my-skills/tree/main/openclaw-skills/ark-tts
metadata: {"openclaw":{"skillKey":"ark-tts","emoji":"🔊","homepage":"https://github.com/luohao-brian/my-skills/tree/main/openclaw-skills/ark-tts","requires":{"bins":["uv"],"anyBins":["python3","python"]},"primaryEnv":"ARK_AGENT_PLAN_API_KEY","install":[{"id":"python-deps","kind":"uv","package":"requests>=2.32,<3"}]}}
---

# Ark TTS

Synthesize Mandarin Chinese or English speech and save the audio locally.

## Commands

```bash
uv run --no-project --with 'requests>=2.32,<3' python3 {baseDir}/scripts/volc_tts.py "Welcome to the briefing." --language en --voice en_male_tim_uranus_bigtts
uv run --no-project --with 'requests>=2.32,<3' python3 {baseDir}/scripts/volc_tts.py "欢迎收听" --model doubao-seed-tts-3.0 --language zh --instruction "语气平稳" --timestamps
```

## Contract

1. Default to Seed TTS 2.0 through Agent Plan. Map `ARK-API` or `方舟 API` to `--backend ark-api`. Map `ARK-AGENT-PLAN` or `方舟 Agent Plan` to `--backend ark-agent-plan`. An explicit `--model doubao-seed-tts-3.0` selects direct HTTP and uses `ARK_TTS_X_API_KEY`. Keep the selected route on errors.
2. Pass `--language zh` for Mandarin or `--language en` for English. The script validates the language before making a request. Choose a voice that supports it using [references/ark-tts.md](references/ark-tts.md).
3. For 3.0, pass the spoken text separately from `--instruction` and use `--timestamps` for word timing.
4. Return the JSON `local_path` for the saved audio and `transcript_path` when timing is available. The default output directory is `./outputs/tts/`. Surface provider errors and incomplete streams as failures.
