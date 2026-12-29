# Gemini Omni 1.2 Flash video

GenImage supports `google/gemini-omni-flash-1-2` via the KIE task endpoint
`POST /api/v1/jobs/createTask`. Status polling and MP4 download use the existing
shared task infrastructure.

## Generating a scene from Markdown

The example `examples/scenes/gemini-omni-video.md` can first be checked without an API
call:

```cmd
genimage-scene examples\scenes\gemini-omni-video.md --dry-run --json
```

For a real run, the project must be installed and `KIE_API_KEY` set. Then:

```cmd
genimage-scene examples\scenes\gemini-omni-video.md --out output
```

The result is saved as `.mp4` under `output\gemini-omni-sample\`.

Local reference images can be defined in `## References` and used in the prompt or style
via `#alias`. They are uploaded before the task is created. Gemini allows up to six
reference images per task. The dry run shows the actual request structure; reference
URLs are replaced there by `upload://...`.

## Markdown settings

```markdown
## Settings
- media_type: video
- model: google/gemini-omni-flash-1-2
- aspect_ratio: 16:9
- resolution: 720p
- duration: 8
```

- `aspect_ratio`: `16:9`, `9:16` or `auto`; default `16:9`.
- `resolution`: `360p`, `720p`, `1080p` or `4k`; default `720p`.
- `duration`: required for text/reference image generation, integer `3`–`15`.
- `variants` is executed as separate tasks, as with other models.

Markdown scene processing supports text/reference image generation. For first/last
frame and video edit modes, the typed request model below can be used directly.

## Request API

```python
from pathlib import Path

from genimage import KieClientFactory, KieConfig
from genimage.models import (
    GeminiOmniInput,
    GeminiOmniResolution,
    GeminiOmniTaskRequest,
)

request = GeminiOmniTaskRequest(
    input=GeminiOmniInput(
        prompt="A cinematic continuous shot of a dog running through a valley",
        duration=8,
        aspect_ratio="16:9",
        resolution=GeminiOmniResolution.P720,
        image_urls=("https://example.com/reference.png",),
    )
)

result = KieClientFactory(KieConfig.from_env()).gemini_omni_video_generator().generate(
    request, Path("output"), file_stem="valley"
)
print(result.files)
```

To use a local image, upload it first via
`factory.file_upload_client().upload_file(Path(...))` and put its `download_url` into
`image_urls`.

## Supported modes and limits

`GeminiOmniInput` covers the KIE modes:

1. Text, reference images and/or `character_ids`: `duration` required, 3–15 s.
2. Only `first_frame_url`: `duration` required, 3–15 s.
3. `first_frame_url` and `last_frame_url`: `duration` required, 3–10 s.
4. Video edit via `video_list`: do not send `duration`; the output follows the input video.

The frame modes cannot be combined with `image_urls`, `video_list` or `character_ids`;
`last_frame_url` must not be used alone. According to KIE, video edit may additionally
contain `image_urls` and `character_ids`.

Further limits that the request model checks before the API call:

- at most six `image_urls`;
- at most two `character_ids`;
- at most one video in `video_list`;
- reference image quota: `number of images + (2 if a video is present) <= 7`;
- `seeds` optional, in the range 10000–99999;
- prompt not empty and at most 20000 characters.

The fields `first_frame_url`, `last_frame_url`, `video_list`, `character_ids` and `seeds`
can be passed directly to `GeminiOmniInput`. All media URLs must be publicly accessible.
For video edit, according to KIE the input video must be MP4 and at most 15 seconds long.
