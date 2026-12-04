# Ark STT Reference

## Backends

| `--backend` | Credential | Endpoint |
| --- | --- | --- |
| `ark-agent-plan` (default) | `ARK_AGENT_PLAN_API_KEY` | `wss://openspeech.bytedance.com/api/v3/plan/sauc/bigmodel_nostream` |
| `ark-api` | `ARK_TTS_X_API_KEY` | `wss://openspeech.bytedance.com/api/v3/sauc/bigmodel_nostream` |

Both backends use resource `volc.seedasr.sauc.duration`. Endpoints are fixed,
and the script does not fall back between backends.

## Request

- Header `X-Api-Resource-Id`: `volc.seedasr.sauc.duration`
- Header `X-Api-Request-Id`: a fresh UUID for each connection
- Header `X-Api-Sequence`: `-1`
- This implementation uses the new-console `X-Api-Request-Id` plus `X-Api-Sequence` request form.
- `X-Api-Connect-Id` is an alternative request correlation header used by compatible examples. This implementation does not need to send it; it is not a response-only field.
- `--language zh-CN` sends `audio.language=zh-CN` for Mandarin. `--language en-US` sends `audio.language=en-US` for English. With the flag omitted, the request uses the provider's default recognition.
- [Agent Plan speech API](https://console.volcengine.com/ark/region:cn-beijing/docs/agent-plan-personal-voice-model)
- [Streaming-input ASR protocol and language codes](https://docs.volcengine.com/docs/doubao-voice/unidirectional-streaming-automatic-speech-recognition-websocket?lang=zh)

## Usage

```bash
uv run --no-project --with 'websocket-client>=1.7,<2' python3 {baseDir}/scripts/volc_stt.py ./meeting.wav --language zh-CN
uv run --no-project --with 'websocket-client>=1.7,<2' python3 {baseDir}/scripts/volc_stt.py ./clip.mp3 --backend ark-api --language en-US --raw
```

## Audio Hints

- `wav`, `pcm`, and `mp3` default to codec `raw`.
- `ogg` and `opus` default to codec `opus`.
- The request sample rate is fixed to the provider-supported `16000` Hz.
- WAV and PCM input must be uncompressed signed 16-bit mono audio at 16 kHz; MP3 frame headers must also report 16 kHz.
- The script derives duration from PCM or WAV metadata. It preserves complete MP3 frames and Ogg Opus pages when grouping encoded audio into approximately 100-200 ms packages.
- It paces packages by their calculated audio duration while continuously receiving provider frames, then waits for the final package.
- Invalid or mismatched audio metadata fails before audio packages are sent.
- The result's `language` records the requested language, or `null` for provider default. `--raw` includes the provider payload. Read `raw.result.utterances` for any returned sentence and word timings.

## Failure Reporting

Report:

- The credential missing for the selected backend.
- Empty input file.
- WebSocket connection errors.
- Non-zero ASR response codes.
- Empty final transcript.
