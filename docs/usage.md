# Usage

## Installation

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e .
```

The base installation requires `requests`. For drag and drop in the frontend, also run
`pip install -e ".[frontend]"`.

## API key

Create a key in the kie.ai dashboard and set it as an environment variable (never commit it):

```bash
export KIE_API_KEY=your-key
```

## Prepare a request only (no key, no costs)

```bash
python examples/prepare_request.py
```

## Complete flow

```bash
python examples/generate_character_image.py \
  "The character from the reference image stands on a rooftop in Tokyo at night, neon light" \
  figur.png --ratio 9:16 --resolution 2K --out output
```

## Scene as a batch

```bash
genimage-scene examples/scenes/banana-alps.md --dry-run
genimage-scene examples/scenes/banana-alps.md --compare-prices
```

`--compare-prices` sends nothing and needs no API key. It plans the scene for every
model/resolution with a known rate (Veo lite/fast, Gemini Omni, Grok, MiniMax H3, or the
image models) and lists the total costs in ascending order. `model` and `resolution` are
overridden (also per prompt); aspect ratio, duration, variants and references stay as in
the scene. Unsuitable models (e.g. Grok without a reference image) are listed with a
reason. Top-up bonuses are not included.

See [scene-format.md](scene-format.md) and [batch.md](batch.md).

## Simple scene editor on Windows

After `pip install -e ".[frontend]"` in the project folder:

```powershell
genimage-frontend
```

Alternatively `python -m genimage.frontend`. Tkinter is usually included in the Windows
Python installation. In the window, open a Markdown template, edit style, settings and
prompts, and save. The checkbox enables or disables the respective prompt for both CLI and
UI; **All prompts active** toggles all of them at once. **+ Add prompt** adds another one,
**Delete** removes a prompt after confirmation. Subsequent output file numbers may change
as a result; at least one prompt must remain. Prompt-specific settings and comments still
live in the respective prompt text. In the **References** section, reference images can be
added, selected via **Browse**, edited and deleted. Alternatively, drag a local image file
from Explorer onto a reference row. This only sets the file path; tag and description stay
unchanged. Without the optional frontend package, the file picker is still available. The
tag (e.g. `banana`) is used in the prompt as `#banana`; the optional alias or description
replaces the tag when the prompt is built. Only local file paths are shown, no image
preview. After changing or deleting a tag, its uses in the style and prompts may need to be
adjusted. Reference paths remain valid when saving to a different path.
A start frame for a single video prompt is set with a line like `first_frame: #banana`
directly in the respective prompt text. Alternatively, first click into the desired prompt
and choose **Tag #** on the reference to insert it at the cursor position, or
**As first frame** for the start frame line. An existing start frame in that prompt is
replaced. Start frames only apply to videos and exclude further reference images. Global
start frame settings already present in the template are preserved.
An end frame is set analogously with `last_frame: #alias` (all video models, details in
[scene-format.md](scene-format.md)); in the browser frontend via the **End frame**
selection in the prompt editor.

Each prompt text field has its own scroll bar. **+** and **−** next to "Text box:" adjust
its height for the current session.

**Check** runs a free dry run and shows its output in the window. **Price comparison**
runs `--compare-prices` and shows the total cost of the scene per model, cheapest first
(also free). **Export TXT** runs `--dry-run --txt` and saves the final prompts as a UTF-8
text file next to the template (e.g. `szene.md` → `szene.txt`). An existing export is only
overwritten after confirmation; on errors it remains unchanged. Unsaved changes must be
saved first. **Generate** calls the existing CLI after a cost confirmation. Set the API key
as `KIE_API_KEY` in the environment beforehand; the editor does not store it. As with the
CLI, results end up in the `output` folder relative to the working directory. While a run
is in progress, no second run can be started and the window cannot be closed.

## In your own code

```python
from pathlib import Path
from genimage import KieClientFactory, KieConfig
from genimage.models import AspectRatio, Resolution
from genimage.models import GenerationJob

factory = KieClientFactory(KieConfig.from_env())
print("Credits:", factory.account_client().get_credits())

result = factory.character_image_generator().generate(
    GenerationJob(
        prompt="The character in the rain, film noir",
        reference_images=(Path("figur.png"),),
        aspect_ratio=AspectRatio.LANDSCAPE_16_9,
        resolution=Resolution.R2K,
    ),
    output_dir=Path("output"),
)
print(result.files)
```

## Tests

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

The tests run without network and without a key (fakes instead of real clients).

## Notes

- Prices and credits per image: see the kie.ai pricing page; `TaskDetail.credits_consumed` shows the actual consumption.
- Result URLs are valid for 14 days, uploaded reference images for 24 hours.
- Tested live (Oct. 2026): text-to-image at 1K cost 18 credits and took approx. 27 s;
  the file upload is free and returns a `tempfile.redpandaai.co` URL.
