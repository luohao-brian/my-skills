# Ark TTS Reference

## Routes

| Model selector | Backend | Credential | API |
| --- | --- | --- | --- |
| `seed-tts-2.0` (default) | `ark-agent-plan` (default) | `ARK_AGENT_PLAN_API_KEY` | `https://openspeech.bytedance.com/api/v3/plan/tts/unidirectional` |
| `seed-tts-2.0` | `ark-api` | `ARK_TTS_X_API_KEY` | `https://openspeech.bytedance.com/api/v3/tts/unidirectional` |
| `doubao-seed-tts-3.0` | `ark-api` | `ARK_TTS_X_API_KEY` | `https://voice.cn-beijing.volces.com/api/v3/text-to-speech/{voice_id}/streaming` |

Seed TTS 2.0 uses resource ID `seed-tts-2.0` and a [2.0 preset voice](seed-tts-2.0-voices.md). Its default voice is `zh_female_vv_uranus_bigtts`. Seed TTS 3.0 sends the voice ID in the URL and the model ID in the request body. Choose a [3.0 preset voice](https://docs.volcengine.com/docs/doubao-voice/voice-list-3-0-1?lang=zh) or a 3.0 voice that the account is entitled to use. The default is `multi_female_tuanzi_v3_uranus_bigtts`. Selecting 3.0 with `--backend ark-agent-plan` returns a parameter error. [2.0 HTTP protocol](https://docs.volcengine.com/docs/doubao-voice/unidirectional-streaming-text-to-speech-http?lang=zh) · [Agent Plan voices](https://console.volcengine.com/ark/region:cn-beijing/docs/agent-plan-personal-voice-model) · [3.0 HTTP protocol](https://docs.volcengine.com/docs/doubao-voice/seed-tts-3-0-http-streaming?lang=zh)

## Languages and timing

| Language | CLI | 2.0 `explicit_language` | 3.0 `language_code` |
| --- | --- | --- | --- |
| Mandarin Chinese | `zh` | `zh-cn` | `zh` |
| English | `en` | `en` | `en` |

Mandarin is the CLI default. The aliases `zh-CN` and `en-US` map to the same settings. For English with 2.0, choose an English voice such as `en_male_tim_uranus_bigtts`. The script requests word timing with 2.0 and with 3.0 when `--timestamps` is passed. [3.0 timing support](https://docs.volcengine.com/docs/doubao-voice/seed-tts-3-0-language-support?lang=zh)

```bash
uv run --no-project --with 'requests>=2.32,<3' python3 {baseDir}/scripts/volc_tts.py "Welcome to the briefing." \
  --backend ark-api --language en --voice en_male_tim_uranus_bigtts --output ./briefing.mp3
uv run --no-project --with 'requests>=2.32,<3' python3 {baseDir}/scripts/volc_tts.py "欢迎收听简报。" \
  --model doubao-seed-tts-3.0 --language zh --timestamps --output ./speech.mp3
```

## Seed TTS 3.0 controls

| Capability | Input |
| --- | --- |
| Reading instructions | Repeat `--instruction` to send `voice_settings.instructions`. For local emotions or sound tags, place documented inline tags in the text. |
| Text or SSML | Pass a positional text argument of up to 10000 characters, or use `--ssml-file` with supported SSML tags. |
| Voice and speed | Set `--voice` and `--speed`. For 3.0 expression, use instructions or inline tags. The `--emotion` option is for 2.0. |
| Audio encoding | Set `--format` to `mp3`, `pcm`, or `ogg_opus`. MP3 and PCM default to 24 kHz. Ogg Opus uses 48 kHz. |
| Advanced configuration | `--options-file` accepts the 3.0 HTTP fields `language_code`, `output_format`, `voice_settings`, `enable_subtitle`, `pronunciation_dictionary`, `session_id`, `watermark`, `text_normalization`, `enable_markdown_filter`, and `silence_duration`. Matching CLI flags take precedence. |

[3.0 HTTP fields](https://docs.volcengine.com/docs/doubao-voice/seed-tts-3-0-http-streaming?lang=zh) · [Languages and timestamps](https://docs.volcengine.com/docs/doubao-voice/seed-tts-3-0-language-support?lang=zh) · [Inline tags](https://docs.volcengine.com/docs/doubao-voice/audio-emotion-tag-inline-best-practices?lang=zh)

For example, save this options file to control expression, pronunciation, and bitrate:

```json
{
  "voice_settings": {"volume": 1.1, "pitch": -1},
  "pronunciation_dictionary": {"tone": ["北京/(bei3)(jing1)"]},
  "output_format": {"format": "mp3", "sample_rate": 24000, "bit_rate": 64000},
  "text_normalization": true
}
```

```bash
uv run --no-project --with 'requests>=2.32,<3' python3 {baseDir}/scripts/volc_tts.py "欢迎收听北京故事。" \
  --model doubao-seed-tts-3.0 --language zh --instruction "以讲解员的语气平稳朗读" \
  --timestamps --options-file ./voice-options.json --output ./speech.mp3
```

## Output and errors

Success JSON includes `success`, `type`, `backend`, `resource_id`, `language`, `local_path`, `transcript_path`, `transcript_segments`, `format`, `bytes`, `speaker`, `sample_rate`, and `speed`. Seed TTS 3.0 additionally reports `model`, with `resource_id` set to `null`.

When timing is available, `speech.mp3` has a sibling `speech.transcript.json`. The transcript is a JSON array of segments with words and millisecond timestamps. The provider returns the timing in the same synthesis call.

```json
[
  {"id": 0, "text": "欢迎", "start_time_ms": 80, "end_time_ms": 440, "words": [
    {"text": "欢", "start_time_ms": 80, "end_time_ms": 160},
    {"text": "迎", "start_time_ms": 360, "end_time_ms": 440}
  ]}
]
```

3.0 HTTP delivers audio and alignment in a JSONL stream. A successful result includes nonempty audio and a `final` event with `TTS_STREAM_FINAL_REASON_CLOSED`. An `error` event fails the call even if the HTTP status was 200. Report missing credentials, provider errors, a missing terminal event, or file errors as failed calls. [3.0 streaming events](https://docs.volcengine.com/docs/doubao-voice/seed-tts-3-0-http-streaming?lang=zh) · [3.0 error codes](https://docs.volcengine.com/docs/doubao-voice/seed-tts-3-0-errors?lang=zh)
