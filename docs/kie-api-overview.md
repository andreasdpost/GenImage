# Overview of the kie.ai APIs

As of October 2026, source: <https://docs.kie.ai/market/quickstart>.

All endpoints authenticate with `Authorization: Bearer <API_KEY>`.

**Important:** kie.ai responds with HTTP 200 even on errors. The real status is in the
`code` field of the JSON body (`{"code": ..., "msg": ..., "data": ...}`).

## Shared endpoints (for all Market models)

| Purpose | Method + URL | In code |
|---|---|---|
| Create task | `POST https://api.kie.ai/api/v1/jobs/createTask` | `JobsClient.create_task` |
| Task status/result | `GET https://api.kie.ai/api/v1/jobs/recordInfo?taskId=…` | `JobsClient.get_task` |
| Credit balance | `GET https://api.kie.ai/api/v1/chat/credit` | `AccountClient.get_credits` |
| Webhook callback | `callBackUrl` in the request | modeled as a field only |

## File upload API (different host!)

Base URL `https://kieai.redpandaai.co`. Needed because reference images must be passed
as a **URL**, not as a file.

| Variant | Path | In code |
|---|---|---|
| Multipart stream (any size) | `POST /api/file-stream-upload` | `FileUploadClient.upload_file` |
| Remote URL | `POST /api/file-url-upload` | `FileUploadClient.upload_from_url` |
| Base64 (≤ 10 MB) | `POST /api/file-base64-upload` | not implemented |

Uploaded files are **deleted after 24 hours**.

## Error codes

| Code | Meaning |
|---|---|
| 401 | API key missing/invalid |
| 402 | Insufficient credits |
| 408 | No result after 10 minutes |
| 422 | Validation error |
| 429 | Rate limit |
| 455 | Maintenance |
| 500 / 501 | Server error / generation failed |
| 505 | Feature disabled |

In code, they are raised as `genimage.errors.KieApiError(code, message)`.

## Other models in the Market

According to the quickstart, there are (besides Google Nano Banana / Imagen 4) among others:

- **Image:** Z-Image, Grok Imagine, Flux-2, Ideogram (Character), Qwen, Recraft (Upscale, Background Removal), Topaz (Upscale)
- **Video:** Kling, Bytedance Seedance, Hailuo, Wan, Grok Imagine Video
- **Audio:** ElevenLabs (TTS, STT), Suno (separate endpoints)
- **Chat:** Gemini 2.5 Pro

Most of them use the same `createTask`/`recordInfo` pair and differ only in `model` and
`input`. A new model therefore only needs a new input dataclass and a mapper, not a new
client.

## Reachability check

A call without a key returns, as expected:

```json
{"code":401,"msg":"Unauthorized – Authentication failed. ..."}
```
