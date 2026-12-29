# Veo 3.1

GenImage supports **KIE Veo 3.1** (`model: "veo-3-1"`) as well as
[Gemini Omni 1.2 Flash](gemini-omni.md). Veo tasks use the same endpoints as image
generation:

- `POST /api/v1/jobs/createTask`
- `GET /api/v1/jobs/recordInfo?taskId=…`

## Prerequisites

First install the project from the repository. The commands below are written for
`cmd.exe` on Windows:

```cmd
cd /d F:\code\GenImage
python -m pip install -e .
set KIE_API_KEY=your-kie-api-key
```

The API key is created in the kie.ai dashboard. It should not be stored in files or
committed to Git. With `setx`, the key can be set permanently for newly opened terminals:

```cmd
setx KIE_API_KEY "your-kie-api-key"
```

After `setx`, a new terminal must be opened.

## Reference image + video prompt

For a video from a local reference image, the intended flow is:

1. Upload the local image via the file upload API.
2. Put the returned public URL into `image_urls`.
3. Create a `REFERENCE_2_VIDEO` task.
4. Wait until the task has completed successfully.
5. Download the generated video to the output directory.

The complete example is in `examples/generate_reference_video.py`. First place an image,
for example:

```text
examples/references/character.png
```

Then start the example like this:

```cmd
python examples\generate_reference_video.py examples\references\character.png --out output
```

The script uploads the image automatically, sends the default prompt to Veo, polls the
task and saves the result, for example as:

```text
output\reference_video.mp4
```

A custom video prompt can be passed with `--prompt`:

```cmd
python examples\generate_reference_video.py examples\references\character.png --prompt "The character from the reference image walks through a rain-soaked futuristic street at night, slow camera move, cinematic lighting" --out output
```

The aspect ratio and the Veo tier can also be chosen:

```cmd
python examples\generate_reference_video.py examples\references\character.png --ratio 9:16 --model veo3 --out output
```

Available values for `--model` are `veo3_fast`, `veo3_lite` and `veo3`.
Available values for `--ratio` are `16:9` and `9:16`.

## Multiple videos from a Markdown scene

For multiple video prompts, `genimage-scene` can use the same Markdown structure as for
images. A complete example is in `examples/scenes/banana-video.md`:

```markdown
## Settings
- media_type: video
- model: veo3_fast
- aspect_ratio: 16:9
- duration: 8
- variants: 1

## References
- #banana: ../references/banana.png | the banana character

# Prompt: Walk through the Alps
#banana walks through the snowy Alps while the camera follows from behind.
```

First, the scene can be checked without an API call:

```cmd
genimage-scene examples\scenes\banana-video.md --dry-run --json
genimage-scene examples\scenes\banana-video.md --dry-run --txt > test.txt
```

The real run uploads the reference images used, creates one Veo task per prompt and
variant, waits for `SUCCESS` and saves the results as `.mp4` under
`output\banana-video\`:

```cmd
genimage-scene examples\scenes\banana-video.md --out output
```

The shared scene structure still supports image scenes. Alternatively, the media type can
be forced globally via the CLI:

```cmd
genimage-scene examples\scenes\banana-video.md --media video --out output
```

### Example in your own Python code

At its core, the example script corresponds to the following flow:

```python
from pathlib import Path

from genimage import KieClientFactory, KieConfig
from genimage.models import (
    Veo3Input,
    Veo3TaskRequest,
    VeoGenerationType,
    VeoModel,
)

factory = KieClientFactory(KieConfig.from_env())

uploaded = factory.file_upload_client().upload_file(
    Path("examples/references/character.png")
)

request = Veo3TaskRequest(
    input=Veo3Input(
        prompt=(
            "The character from the reference image walks through a snowy "
            "mountain landscape, slow camera move, cinematic lighting."
        ),
        image_urls=(uploaded.download_url,),
        model=VeoModel.FAST,
        aspect_ratio="16:9",
        duration=8,
        generation_type=VeoGenerationType.REFERENCE_2_VIDEO,
    )
)

result = factory.veo_video_generator().generate(
    request=request,
    output_dir=Path("output"),
    file_stem="character_video",
)

print(result.files)
```

## Important rules for reference videos

- `REFERENCE_2_VIDEO` requires at least one and at most three images.
- The images must be passed to Veo as publicly accessible URLs.
- Local images are uploaded beforehand via the separate file upload host.
- Reference videos with `REFERENCE_2_VIDEO` currently only support `8` seconds.
- According to the API documentation, the uploaded reference image remains accessible
  for 24 hours.
- According to the API documentation, the video result URL is valid for 14 days; the
  example downloads it locally right away.
- The prompt should explicitly mention the reference, for example
  "The character from the reference image …", so that identity and appearance are carried
  over as consistently as possible.

For a pure text-to-video task, no image is uploaded. `VeoGenerationType.TEXT_2_VIDEO` is
used instead; depending on the API schema, other durations such as 4 or 6 seconds are
possible in this mode.

The typed request model is `Veo3TaskRequest` with `Veo3Input`. According to the KIE
schema, the Veo tier selection is in `input.model`:

```python
from pathlib import Path

from genimage import KieClientFactory, KieConfig
from genimage.models import Veo3Input, Veo3TaskRequest, VeoGenerationType, VeoModel

request = Veo3TaskRequest(
    input=Veo3Input(
        prompt="A cinematic dog running through an alpine valley",
        model=VeoModel.FAST,
        aspect_ratio="16:9",
        duration=6,
        generation_type=VeoGenerationType.TEXT_2_VIDEO,
    )
)

result = KieClientFactory(KieConfig.from_env()).veo_video_generator().generate(
    request, Path("output"), file_stem="alps"
)
print(result.files)
```

For `REFERENCE_2_VIDEO`, one to three publicly accessible URLs can be passed; this mode
only supports eight seconds. Local images must be uploaded beforehand via
`FileUploadClient`.

The shared task infrastructure (`JobsClient`, `TaskPoller`, `TaskSubmitter`,
`TaskDetail`) is used by both video adapters. The Gemini request model and mapping are
separate from Veo; details are in [`gemini-omni.md`](gemini-omni.md).
