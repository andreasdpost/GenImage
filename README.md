# GenImage

**Generate AI images and videos with Google Nano Banana Pro, Veo 3.1 and more – pay per
generation via the [kie.ai](https://kie.ai) API, no subscription needed.**

GenImage is a local, open-source toolkit that combines

- a **browser-based editor** for planning and running generations,
- a **Markdown template format ("scenes")** that turns a whole shot list into one batch, and
- a typed **Python client** for the kie.ai API.

## Why?

The newest image and video models (Nano Banana Pro, Veo 3.1, …) are usually bundled into
monthly subscriptions. [kie.ai](https://kie.ai) offers the same models through a
pay-as-you-go API: you buy credits and pay only for what you actually generate.

The catch: a raw API is tedious to use for creative work – uploading reference images,
building JSON requests, polling tasks, downloading results. GenImage removes that friction:

- **No subscription** – bring your own kie.ai API key and pay per image or video.
- **Templates instead of copy & paste** – define style, settings and reference images once
  and write any number of prompts in a single Markdown file.
- **Consistent characters** – tag reference images with aliases like `#banana` and use them
  directly in your prompts; only the images actually referenced are uploaded.
- **Know the cost first** – *Check* (dry run) validates a scene for free, *Prices* compares
  the cost across models before you spend any credits.
- **Batch runs** – generate all prompts and variants of a scene in one go; results are
  downloaded into an output folder automatically.

## Supported models

| Type  | Models |
|-------|--------|
| Image | Google Nano Banana Pro, Nano Banana 2 |
| Video | Google Veo 3.1, Gemini Omni 1.2 Flash, Grok Imagine Video 1.5, MiniMax |

See [`docs/`](docs/README.md) for model-specific options.

## A scene template

```markdown
# Scene: Banana in the Alps

## Style
Photo-realistic, cinematic Alpine setting, natural light, subtle film grain.

## Settings
- aspect_ratio: 21:9
- resolution: 1K
- variants: 1

## References
- #banana: ../references/banana.png | the cartoon banana character with sunglasses

# Prompt: Arrival at the mountain hut
#banana walks up a narrow gravel path towards a wooden mountain hut.

# Prompt: Close-up portrait
aspect_ratio: 4:5
variants: 2
Close-up of #banana, mountains reflected in its sunglasses.
```

Each `# Prompt:` becomes one generation task (times `variants`). Prompt-level settings
override the global ones. Full reference: [Scene format](docs/scene-format.md).

## Getting started

Requirements: Python 3.10+ (with Tkinter, included in the standard Windows/macOS
installers) and a [kie.ai API key](https://kie.ai).

```bash
git clone https://github.com/andreasdpost/GenImage.git
cd GenImage
python -m venv .venv
```

Install (Windows CMD):

```cmd
.venv\Scripts\python.exe -m pip install -e ".[frontend]"
```

Install (macOS/Linux):

```bash
.venv/bin/python -m pip install -e ".[frontend]"
```

### Web frontend

Set your API key in the same terminal and start the editor – it opens in your browser:

```cmd
set "KIE_API_KEY=your-api-key"
start.bat
```

On macOS/Linux: `export KIE_API_KEY=your-api-key` and `.venv/bin/python -m genimage.web`.
You can also pass a scene directly, e.g. `python -m genimage.web examples/scenes/banana-alps.md`.

- **Open** a scene template, e.g. `examples/scenes/banana-alps.md`.
- The list view shows all prompts; click one to open the editor
  (Esc closes, Ctrl+S applies and saves, Alt+←/→ switches prompts).
- Reference images are shown as thumbnails. Images dropped into the browser are copied
  into the `references` folder next to the scene.
- **Check** validates the scene for free, **Prices** compares costs,
  **Generate** runs the batch and uses kie.ai credits.

The server only listens on `127.0.0.1` (default port 8765; `--port` changes it,
`--no-browser` skips opening the browser). Stop it with Ctrl+C.
A legacy Tkinter window is still available via `python -m genimage.frontend`.

### Command line

```bash
genimage-scene examples/scenes/banana-alps.md --dry-run        # validate, no key, no cost
genimage-scene examples/scenes/banana-alps.md                  # generate images
genimage-scene examples/scenes/banana-video.md                 # generate videos
genimage-scene examples/scenes/gemini-omni-video.md --dry-run --json   # inspect the request
```

### Python API

```bash
python examples/prepare_request.py        # shows the request only, no key needed
python examples/generate_character_image.py "The character in a café" character.png --ratio 16:9 --resolution 2K
python examples/generate_reference_video.py examples/references/banana.png --out output
```

## Security

Your API key is read from the `KIE_API_KEY` environment variable. Never store it in
scene files or commit it (`.env` is git-ignored; see `.env.example`).

## Troubleshooting: extra package index

If pip asks for credentials of an additionally configured package index and aborts with
`EOFError`, reset the pip settings for the current terminal and use PyPI:

```cmd
set "PIP_CONFIG_FILE=NUL"
set "PIP_EXTRA_INDEX_URL="
set "PIP_INDEX_URL=https://pypi.org/simple"
.venv\Scripts\python.exe -m pip install -e ".[frontend]"
```

## Screenshots

![Prompt list with reference thumbnails](docs/assets/main_view.png)

![Prompt editor with reference picker](docs/assets/prompts_view.png)

![Reference editor and check output](docs/assets/reference_view.png)


## Documentation

- [Usage](docs/usage.md#simple-scene-editor-on-windows)
- [Scene format](docs/scene-format.md)
- [Batch runs](docs/batch.md)
- [Architecture](docs/architecture.md)
- [All docs](docs/README.md)

## Disclaimer

GenImage is an independent project and is not affiliated with kie.ai, Google, xAI or
MiniMax. Generations are billed by kie.ai according to their pricing; you are responsible
for the costs and for complying with the providers' terms of use.

## License

[MIT](LICENSE)
