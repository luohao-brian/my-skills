---
name: ark-seed-audio
description: 使用方舟 Seed Audio 1.5 生成普通话或英语对白、音效和配乐，支持参考素材、音频分轨和中英视频翻配。
homepage: https://github.com/luohao-brian/my-skills/tree/main/openclaw-skills/ark-seed-audio
metadata: {"openclaw":{"skillKey":"ark-seed-audio","emoji":"🎧","homepage":"https://github.com/luohao-brian/my-skills/tree/main/openclaw-skills/ark-seed-audio","primaryEnv":"ARK_API_KEY","requires":{"bins":["python3"],"env":["ARK_API_KEY"]}}}
---

# Ark Seed Audio

Generate audio, separate tracks, or dub video with Seed Audio 1.5 through the Ark Content Generation API. The script uses `ARK_API_KEY`.

## Commands

```bash
python3 {baseDir}/scripts/seed_audio.py --prompt-file ./scene.txt --output "$HOME/Documents/agent-workspace/scene.wav"
python3 {baseDir}/scripts/seed_audio.py --request-file ./request.json --output-dir "$HOME/Documents/agent-workspace"
```

## Contract

1. For prompt-driven audio, pass text or `--prompt-file` with the complete Mandarin or English dialogue. When the user specifies voices, pass them in `@音频N` order and use `--list-voices` for preset IDs.
2. Read [references/usage.md](references/usage.md) for media references, track separation, or dubbing with `--request-file`. Use only the reference items the task specifies. A video by itself uses one `reference_video`.
3. For dubbing, use `target_language` `zh` or `en`. Pass the unopened SRT address file to `--subtitle-url-file` and use `test -s` for presence checks. For private signed addresses, a file containing `env:VARIABLE` lets the script resolve the address directly. For silence outside the cues, add `--mute-outside-srt` and use the saved input SRT to check the final files.
4. Pass the requested output format explicitly with `--output-dir`, for example `--format mp3`. Use `--output` for a single audio file. Return the requested files from `artifacts` and report any provider, download, or processing failure.
