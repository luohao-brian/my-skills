# Seed Audio 1.5

The script posts to `https://ark.cn-beijing.volces.com/api/v3/contents/generations` with `Authorization: Bearer $ARK_API_KEY`. The default model is `doubao-seed-audio-1-5-261128`. A request file can specify an existing Seed Audio 1.5 endpoint ID in `model`. The same request returns downloadable audio and optional video or subtitle URLs. [API reference](https://ark.volcengine.com/region:cn-beijing/docs/generate-audio-api)

## Generate from text

Describe the sound effects, music, and timing. Include complete spoken lines in Mandarin or English. Pass plain text, or use `--prompt-file` for a script.

```bash
python3 {baseDir}/scripts/seed_audio.py "室内一声清脆的铃响，尾音自然衰减，约 4 秒" --output ./bell.wav
python3 {baseDir}/scripts/seed_audio.py --list-voices 云舟
python3 {baseDir}/scripts/seed_audio.py --prompt-file ./dialogue.txt \
  --voice zh_female_vv_uranus_bigtts --voice zh_male_m191_uranus_bigtts \
  --include subtitles.srt --output ./dialogue.mp3
```

Refer to the voices as `@音频1` and `@音频2` in the prompt. Each `--voice` becomes a reference audio item. The preset CLI catalog mirrors the TTS 2.0 catalog. A registered custom voice can be provided as `--voice file://<file-id>`. Register it through the Files API with `purpose=voice` and the Seed Audio 1.5 model ID, then use the active file ID. [Prompt guide](https://ark.volcengine.com/region:cn-beijing/docs/seed-audio-1-5-prompt-guide) · [Fixed voices](https://ark.volcengine.com/region:cn-beijing/docs/seed-audio-1-5#speaker-preset)

A request file can also use text generation with `{"content":[{"type":"text","text":"生成一段约 5 秒的轻柔钢琴前奏"}]}`.

## Generate from media references

Use one text item plus either one image, one video, up to six audio references, or one video plus up to six audio references. Use `reference_image`, `reference_video`, and `reference_audio` on their respective media entries. With a video-only reference, let the model choose the voice from the prompt and the video. Add a recording or preset only when requested. Audio references can be public URLs, supported audio data URIs, `speaker://<speaker-id>`, or `file://<file-id>`. Image references accept public URLs or supported image data URIs, with both dimensions between 300 and 6000 pixels. Video references accept public HTTP(S) URLs or authorized TOS URIs. [Reference combinations](https://ark.volcengine.com/region:cn-beijing/docs/seed-audio-1-5#omni-reference-to-audio) · [Input limits](https://ark.volcengine.com/region:cn-beijing/docs/seed-audio-1-5#input-material-limits)

```json
{
  "content": [
    {"type": "text", "text": "为画面生成轻柔配乐，用普通话朗读：你好，欢迎收听今天的简报。"},
    {"type": "video_url", "video_url": {"url": "https://example.com/scene.mp4"}, "role": "reference_video"}
  ],
  "output_format": "mp3",
  "include": ["video_url", "subtitles.jsonl"]
}
```

## Separate tracks

Combine one instruction with one recording using `separate_audio`. The response contains up to six audio tracks, each with its own local file. [Separation examples](https://ark.volcengine.com/region:cn-beijing/docs/seed-audio-1-5#separate-audio)

```json
{
  "content": [
    {"type": "text", "text": "分别提取对白、背景音乐和音效。"},
    {"type": "audio_url", "audio_url": {"url": "https://example.com/mix.wav"}, "role": "separate_audio"}
  ],
  "output_format": "wav"
}
```

## Dub a video

Use one video with role `dubbing_video`. Set `dubbing_config.target_language` to `zh` for Mandarin or `en` for English. Automatic translation uses Mandarin or English source speech and can use `dubbing_config.glossaries`. Both modes support `dialogue_enhancement`. [Dubbing modes](https://console.volcengine.com/ark/region:cn-beijing/docs/seed-audio-1-5#dubbing-video)

```json
{
  "content": [
    {"type": "video_url", "video_url": {"url": "https://example.com/source.mp4"}, "role": "dubbing_video"}
  ],
  "dubbing_config": {
    "target_language": "zh",
    "glossaries": [{"source": "ModelArk", "target": "ModelArk"}],
    "dialogue_enhancement": "medium"
  },
  "output_format": "mp3",
  "include": ["video_url", "subtitles.srt", "subtitles_source.srt"]
}
```

Save any of the structured bodies as JSON and run:

```bash
python3 {baseDir}/scripts/seed_audio.py --request-file ./request.json --output-dir ./outputs
```

### Dub from an external SRT

Set the same target language as the UTF-8 SRT. Omit `glossaries` for this mode. For a signed address, set it in the caller's environment and put only a reference such as `env:MY_SUBTITLE_URL` in the address file. The script resolves that variable without printing the address. Use `test -s` to check the address file, then pass it unopened. Inspect the saved input SRT for cue text and timing. A file containing a literal URL or a native `custom_subtitle` object is also accepted.

```bash
python3 {baseDir}/scripts/seed_audio.py --request-file ./dub.json --format mp3 \
  --subtitle-url-file ./subtitle.url --mute-outside-srt --output-dir ./outputs
```

Use `--mute-outside-srt` when the requested audio should be silent outside the input cues. It uses FFmpeg to silence the entire track, including background audio, in those gaps. It supports WAV, MP3, and Ogg Opus and also applies the timing to a returned video. The script keeps the service originals at `artifacts[].provider_local_path` and saves the input SRT as an artifact with channel `input`. The flag reads the original SRT over HTTP(S). Pass the local SRT copy after the flag for a TOS URI or when the copy is already available.

For a strict SRT task, compare the delivered speech and its timing with the supplied cues. The provider soundtrack can contain extra speech when its SRT matches the input. Use the returned `artifacts` list for available subtitles. [External SRT contract](https://console.volcengine.com/ark/region:cn-beijing/docs/generate-audio-api)

## Output and failures

- `--format` and `--sample-rate` override the matching JSON settings. If neither the request nor `--format` sets a format, a recognized `--output` suffix selects it. The default is WAV at 44.1 kHz. Ogg Opus uses 48 kHz and the `.ogg` suffix. The JSON body also supports `audio_config` controls, `include`, and `watermark`. Use the original speed for synchronized video output. [Output settings](https://ark.volcengine.com/region:cn-beijing/docs/seed-audio-1-5#output-config)
- The script stages the returned media before publishing it. With `--output-dir`, use the returned paths in the new run folder. With `--output`, optional video and subtitles go in an adjacent artifacts folder. Video and subtitle URL availability depends on the task and `include` values. [Response fields](https://ark.volcengine.com/region:cn-beijing/docs/generate-audio-api#响应参数)
- Success JSON includes `model`, `task`, `request_id`, `format`, `sample_rate`, `local_path`, `artifacts`, and `usage`. Dubbing also reports `target_language`. A single audio track has a top-level `local_path`. Artifacts include the local path, byte count, and any returned track labels or subtitle channels.
- The default timeout is 300 seconds, or 900 seconds for video dubbing. Use `--timeout` for jobs that need more time. Failures exit nonzero and include a provider request ID when available. [Dubbing time and limits](https://ark.volcengine.com/region:cn-beijing/docs/seed-audio-1-5#dubbing-video)
