# Scene format (Markdown)

A scene is a Markdown file with a **global header** and any number of **prompts**.
Each prompt becomes one image or video. Examples:
[`examples/scenes/banana-alps.md`](../examples/scenes/banana-alps.md) and
[`examples/scenes/banana-video.md`](../examples/scenes/banana-video.md).

```markdown
# Scene: Mountain Trip                 ← optional; otherwise the file name. Determines the output folder.

## Style                               ← prepended to EVERY prompt (multi-line allowed)
Photo-realistic ultra-cinematic Alpine setting. Shot on Arri Alexa, anamorphic 2.39:1.

## Settings                            ← global settings, one per line
- media_type: image                   ← `image` (default) or `video`
- model: nano-banana-pro              ← image: `nano-banana-pro` or `nano-banana-2`
- aspect_ratio: 21:9
- resolution: 2K
- output_format: png
- duration: 8                         ← video: 4, 6 or 8 seconds
- variants: 1                          ← images per prompt (default 1)

## References                          ← list of all reference images: #name: file | description
- #man: chars/man.jpg | the man with a grey beard
- #car: chars/car.jpg | the red vintage car

# Prompt: Arrival at the hut           ← title → file name 01_arrival-at-the-hut.png
#man gets into #car in front of the hut.

# Prompt: Car only                     ← per-prompt settings override the global ones
aspect_ratio: 16:9
variants: 2                            ← → 02_car-only_v1.png, 02_car-only_v2.png
#car parked on a mountain pass.
```

## Rules

| Element | Meaning |
|---|---|
| `# Prompt: <title>` | Start of a prompt. Everything up to the next `# Prompt:` line is prompt text. Case-insensitive. |
| `# Scene: <name>` | Name of the scene, header only. |
| `## Style` | Free text up to the next heading. Final prompt = `Style` + blank line + prompt text. |
| `## Settings` | Only `key: value` lines (with or without `- `). Unknown lines are an error. |
| `## References` | One line per image: `- #name: path | description`. |
| `<!-- ... -->` | Comment, ignored (also across multiple lines). |

### Disabling prompts

A marker directly below the prompt heading disables the prompt without deleting it:

```markdown
# Prompt: Later
<!-- genimage:disabled -->
This prompt is not generated for now.
```

Removing the marker re-enables it. Disabled prompts are skipped in the dry run and during
generation. Their position is kept so that the file numbers of the remaining prompts stay
unchanged. If all prompts are disabled, the CLI reports an error and does not start a run.
Title, text and settings of disabled prompts must still be valid.

## Video scenes

For a video scene, set `media_type: video` in the global `## Settings` block. `model` can
be `veo3_fast`, `veo3_lite`, `veo3` or `google/gemini-omni-flash-1-2`. Gemini Omni
reference images are selected via `#alias` and uploaded automatically, just like with Veo.

Veo supports 4, 6 or 8 seconds and at most three reference images per prompt; with
references only 8 seconds are allowed. Gemini Omni supports 3–15 seconds and up to six
reference images for text, reference images or characters. The scene integration uses the
text/reference image mode for Gemini.

Example for Gemini Omni:

```markdown
## Settings
- media_type: video
- model: google/gemini-omni-flash-1-2
- aspect_ratio: 16:9
- resolution: 720p
- duration: 8

# Prompt: Walk through the rain
A cinematic continuous shot of a character walking through the rain.
```

Gemini resolutions: `360p`, `720p`, `1080p`, `4k` (default `720p`).
Aspect ratios: `16:9`, `9:16` or `auto` (default `16:9`). Duration: 3–15 seconds.
Without `resolution` or `aspect_ratio`, the Gemini defaults above are used.

Example for Grok Imagine Video 1.5 Preview (image-to-video, always with audio,
1 to 7 reference images; whether the API accepts more than 1 image is unverified):

```markdown
## Settings
- media_type: video
- model: grok-imagine-video-1-5-preview
- resolution: 720p
- duration: 8

## References
- #girl: girl.png | the girl

# Prompt: Coffee
@image1 #girl takes the coffee and says: "Back to work!"
```

Example for MiniMax H3 (`model: minimax-h3`, always with audio). The endpoint is chosen
automatically: without references text-to-video, with `first_frame`/`last_frame`
image-to-video, otherwise reference-to-video (up to 9 images; the first 5 are free, each
additional one costs 4 credits):

```markdown
## Settings
- media_type: video
- model: minimax-h3
- resolution: 768P
- duration: 6
- aspect_ratio: 16:9
```

MiniMax resolutions: `768P` (default in scenes, 8 credits/s) and `2K` (13 credits/s).
Duration 4–15 seconds (default 6). Aspect ratios: `21:9`, `16:9`, `4:3`, `1:1`, `3:4`,
`9:16`; text-to-video defaults to `16:9`, reference-to-video to `adaptive`;
image-to-video does not accept `aspect_ratio`. The endpoints can also be selected directly
(`minimax-h3/text-to-video`, `/image-to-video`, `/reference-to-video`). Reference videos
and audio are only available via `MiniMaxH3Input`.

Grok resolutions: `480p`, `720p` (default in scenes), `1080p`. Aspect ratios:
`1:1`, `16:9`, `9:16`, `4:3`, `3:4`, `3:2`, `2:3`, `auto` (default `auto`).
Duration: 1–15 seconds (default 8). Prompt at most 4096 characters. The model requires a
reference image or start frame; `GrokVideoInput` additionally supports `loop_url`,
`keyframes` and `enable_audio` for direct API use.

Video scenes are checked with the same dry-run command as image scenes:

```cmd
genimage-scene examples\scenes\banana-video.md --dry-run --json
```

A real run uploads the reference images used, creates one model-specific video task per
prompt and variant, waits for completion and saves the results as `.mp4`:

```cmd
genimage-scene examples\scenes\banana-video.md --out output
```

If needed, the media type can also be set via the CLI:

```cmd
genimage-scene examples\scenes\banana-video.md --media video --out output
```

### Settings

| Key | Values | Default |
|---|---|---|
| `aspect_ratio` | Image: `1:1`, `2:3`, `3:2`, `3:4`, `4:3`, `4:5`, `5:4`, `9:16`, `16:9`, `21:9`, `auto`; additionally for Banana 2: `1:4`, `4:1`, `1:8`, `8:1`; Gemini video: `16:9`, `9:16`, `auto` | Image: `1:1`; Gemini: `16:9` |
| `resolution` | Image: `1K`, `2K`, `4K`; Gemini video: `360p`, `720p`, `1080p`, `4k` | Image: `1K`; Gemini: `720p` |
| `output_format` | `png`, `jpg` | `png` |
| `media_type` | `image`, `video` | `image` |
| `model` | Image: `nano-banana-pro`, `nano-banana-2`; video: `veo3_fast`, `veo3_lite`, `veo3`, `google/gemini-omni-flash-1-2`, `grok-imagine-video-1-5-preview` | Image: `nano-banana-pro`; video: `veo3_fast` |
| `duration` | Veo: `4`, `6`, `8`; Gemini: `3` to `15` seconds; Grok: `1` to `15` | Veo/Gemini: `8` with reference, otherwise `6`; Grok: `8` |
| `variants` | `1` to `8`: number of images per prompt | `1` |
| `first_frame` | Video only: `#alias` of an entry from `## References` used as the start frame | – |
| `last_frame` | Video only: `#alias` of an entry from `## References` used as the end frame | – |

Precedence: prompt setting → `## Settings` → default.

**Start frame (`first_frame`).** `first_frame: #scene3` sends this image as the first frame
(Gemini Omni: `first_frame_url`, Veo: `FIRST_AND_LAST_FRAMES_2_VIDEO`; both models, all
tiers for Veo). The API then allows no further reference images or characters: other
`#alias` names in the prompt are only replaced by their description, their images are not
sent. The start frame itself must therefore already show the characters. A `#scene3` in
the prompt text is removed.

**End frame (`last_frame`).** `last_frame: #scene4` additionally sets the last frame; the
video then runs from the start frame to the end frame. Supported by all video models:

| Model | Implementation | Restriction |
|---|---|---|
| Veo 3.1 (all tiers) | `FIRST_AND_LAST_FRAMES_2_VIDEO` with `[start, end]` | Start frame required |
| Gemini Omni 1.2 | `first_frame_url` + `last_frame_url` | Start frame required, duration 3–10 s |
| Grok Video 1.5 | `first_frame_url` + `last_frame_url` | Start frame required |
| MiniMax H3 | Image-to-video with `first_frame_url`/`last_frame_url` | End frame also possible on its own |

As with the start frame, no further reference images are sent; the end frame `#alias` is
removed from the prompt text. In the browser frontend, the prompt editor offers the
**End frame** (and **Start frame**) selection for this.

For Nano Banana 2, for example:

```markdown
## Settings
- model: nano-banana-2
- aspect_ratio: 16:9
- resolution: 1K
- output_format: jpg
- variants: 1
```

Individual prompts can override `model`. Nano Banana 2 allows up to ten reference images
per prompt, Pro up to eight. For Banana 2, the dry run estimates 8 credits at 1K, 12 at 2K
and 18 at 4K per image.

### Variants (multiple images per prompt)

The kie.ai API has **no** parameter for the number of images for Nano Banana Pro and
Nano Banana 2; one task returns one image. `variants: N` therefore sends the same request
N times as separate tasks (in parallel, within the rate limit). Consequences:

- **File names:** with `1` as before `03_title.png`, from `2` on → `03_title_v1.png`, `03_title_v2.png`, …
- **Costs:** each variant costs the full price (Pro at 1K ≈ 18 credits). The dry run shows known estimates.
- **Reference images** are still uploaded only once.
- **Resuming** per variant: if only `_v2` is missing, only `_v2` is regenerated.
- Upper limit of 8 as protection against typos (`variants: 20` would be 20 paid tasks).

## Reference images

### Defining

```markdown
## References
- #man: chars/man.jpg | the man with a grey beard
- #car: "chars/car.jpg"
```

- **Name:** starts with a letter, followed by letters, digits, `_` or `-`
  (`#man`, `#red-car`, `#hero_2`). Case-insensitive, must be unique.
- **Path:** relative to the Markdown file, quotes optional. JPEG, PNG or WebP, max. 30 MB.
- **Description** (after `|`, optional): how the image is referred to in the prompt. If
  missing, the name is used (`car`). Tip: write it without your own parentheses, because
  `(reference image N)` follows it.

### Using

Simply write `#name` in the prompt (or in the style). This automatically determines:

1. **Which images are sent:** only those whose `#name` appears in the prompt (including style).
2. **Order:** in order of first appearance, max. 8 (Pro) or 10 (Banana 2) per prompt.
3. **Rewriting before sending**, because the model does not know our names, only
   "reference image 1, 2, …" in the order of `image_input`:
   - first occurrence → `<description> (reference image N)`
   - every further occurrence → `<description>`
   - capitalized at the start of a sentence.

Example with the list above:

| In the file | Sent | `image_input` |
|---|---|---|
| `#man gets into #car.` | `The man with a grey beard (reference image 1) gets into the red vintage car (reference image 2).` | `[man.jpg, car.jpg]` |
| `#car parked on a pass.` | `The red vintage car (reference image 1) parked on a pass.` | `[car.jpg]` |

The number therefore always matches the image actually sent, no matter which images a
prompt uses.

Names used **in the style** apply to every prompt, e.g. `Always show #man in the frame.`

`#1`, `##`, `a#b` are **not names** (digit at the start or in the middle of a word); they
remain unchanged.

## Validation before the run

The dry run reports all problems at once, without sending anything:

- **Format errors** → abort with file and line number: invalid value, prompt without text,
  broken line in `## References`, duplicate name.
- **Errors per prompt** → listed as `✗ [no] title: reason`: unknown `#name`,
  missing/too large/wrong image file, prompt too long, too many references for the
  selected model. A real run only starts when everything is valid.
- **Notes** → `! Note: ...`, e.g. a reference that no prompt uses. The run starts anyway.

For each prompt, the dry run shows the mapping, e.g.
`References: #man → reference image 1 (man.jpg), #car → reference image 2 (car.jpg)`.
