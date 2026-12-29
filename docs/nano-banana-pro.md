# Nano Banana Pro (Google) via kie.ai

Source: <https://docs.kie.ai/market/google/pro-image-to-image>

Text-to-image and image-to-image are **the same model** (`nano-banana-pro`): with an empty
`image_input`, an image is created from the prompt alone; with reference images, it is
image-to-image.

## Request: `POST /api/v1/jobs/createTask`

| JSON field | Type | Required | Values | Data model |
|---|---|---|---|---|
| `model` | string | yes | `nano-banana-pro` | `CreateTaskRequest.model` |
| `callBackUrl` | URL | no | | `CreateTaskRequest.callback_url` |
| `input.prompt` | string | yes | max. 20,000 characters | `NanoBananaProInput.prompt` |
| `input.image_input` | URL[] | no | max. 8; JPEG/PNG/WebP, max. 30 MB each | `NanoBananaProInput.image_urls` |
| `input.aspect_ratio` | string | no | `1:1` (default), `2:3`, `3:2`, `3:4`, `4:3`, `4:5`, `5:4`, `9:16`, `16:9`, `21:9`, `auto` | `AspectRatio` |
| `input.resolution` | string | no | `1K` (default), `2K`, `4K` | `Resolution` |
| `input.output_format` | string | recommended | `png`, `jpg` | `OutputFormat` |

Validation (empty prompt, length, number of images) already happens when
`NanoBananaProInput` is created, not only on the server.

Example (output of `examples/prepare_request.py`):

```json
{
  "model": "nano-banana-pro",
  "input": {
    "prompt": "The character from the reference image sits in a café in Paris, ...",
    "image_input": ["https://example.com/character.png"],
    "aspect_ratio": "16:9",
    "resolution": "2K",
    "output_format": "png"
  }
}
```

Response: `{"code": 200, "msg": "success", "data": {"taskId": "task_nano-banana-pro_…"}}`
→ `CreatedTask(task_id=…)`.

## Status: `GET /api/v1/jobs/recordInfo?taskId=…`

States (`TaskState`): `waiting` → `queuing` → `generating` → `success` | `fail`.

| JSON field | `TaskDetail` data model | Note |
|---|---|---|
| `taskId` | `task_id` | |
| `model` | `model` | |
| `state` | `state` | |
| `resultJson` | `result_urls` | JSON **string** containing `{"resultUrls": [...]}`; URLs valid for 14 days |
| `failCode` / `failMsg` | `fail_code` / `fail_message` | only on `fail` |
| `creditsConsumed` | `credits_consumed` | |
| `costTime` | `cost_time_seconds` | |
| `createTime` / `completeTime` | `created_at` / `completed_at` | ms timestamps → `datetime` (UTC) |

## Callback instead of polling

With `callBackUrl`, kie.ai sends a POST with the same fields as `recordInfo` on
completion. This requires a publicly reachable server and is only worthwhile for a
service; for local scripts, this project uses polling (`TaskPoller`).
