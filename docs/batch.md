# Batch processing

```bash
genimage-scene examples/scenes/banana-alps.md --dry-run          # shows the plan, no key needed
genimage-scene examples/scenes/banana-alps.md --dry-run --json   # + request bodies
genimage-scene examples/scenes/banana-alps.md --dry-run --txt    # final prompts only
genimage-scene examples/scenes/banana-alps.md                    # real run (KIE_API_KEY)
genimage-scene examples/scenes/banana-alps.md --skip-existing    # only generate missing images
genimage-scene examples/scenes/banana-alps.md --force            # overwrite existing images
```

Without installing: `PYTHONPATH=src python -m genimage.cli ...`

Exit code `0` = all OK, `1` = format error, invalid plan, or at least one image failed.

## Dry run

Reads and validates the scene and shows, per prompt, the file name, settings, references
and the full prompt (including style). With `--json` it also shows the request body, in
which reference images appear as `upload://<file>`. **No** API key is read and **nothing**
is sent.

With `--dry-run --txt`, standard output contains the final prompts with their titles as
`# Prompt: <title>`, including style and resolved references, in scene order and separated
by a blank line. Each prompt appears once, regardless of `variants`. If the plan is invalid,
no prompts are printed; the errors go to standard error.

## How a real run works

1. **Submit:** for each prompt, the reference images are uploaded (only once per file)
   and one task is created per variant (`variants`, default 1). kie.ai renders all images in parallel.
2. **Collect:** then each task is awaited (polling every 5 s, max. 10 min) and the image is
   downloaded to `output/<scene-name>/<no>_<title>.png`.

An error in one prompt does not abort the batch; at the end, a summary lists generated,
skipped and failed images as well as the credits consumed.

## Existing files and resuming

If `output/<scene>/<no>_<title>.*` (or `<no>_<title>_v<n>.*`) already exists, the new
result is saved with an incrementing suffix by default, e.g. `01_title-2.png`,
`01_title-3.png`. Existing files remain unchanged; every run therefore generates (and pays
for) all active prompts.

`--skip-existing` instead skips prompts or variants whose file already exists. Use it to
restart after an abort or errors: only the missing images are generated. `--force`
overwrites existing files.

## Rate limit

By default, kie.ai allows **20 new tasks per 10 seconds**. Rejected requests (code `429`)
are not queued; they are lost. Therefore:

- `SlidingWindowRateLimiter` enforces the limit before each `createTask` (waits when the
  window is full).
- `TaskSubmitter` still retries on `429`, with backoff of 10 s, 20 s, 40 s, 80 s;
  after that, the prompt counts as failed.

## Costs

Prices per image (`src/genimage/pricing.py`):

- Nano Banana Pro: 1K 18 credits (measured), 2K 18 and 4K 24 credits
  (according to the pricing page, not re-measured).
- Nano Banana 2: 1K 8 credits (approx. $0.04), 2K 12 (approx. $0.06) and
  4K 18 (approx. $0.09), according to the listed prices.

With the 10 % bonus on larger top-ups, the listed effective dollar prices are roughly
$0.036, $0.054 and $0.081; credit consumption does not change. The dry run calculates in
credits and does not account for any individual top-up bonus. The dollar amount in the
summary after a run is also an approximation at $0.005 per credit, without top-up bonus
or individual discounts.

Video estimates are based on the listed rates:

- Veo 3.1 Lite, 8 s: 30 credits (approx. $0.15) per video.
- Veo 3.1 Fast, 8 s: 60 credits (approx. $0.30) per video.
- Gemini Omni Flash 1.2, 720p: 9 credits (approx. $0.045) per output second.

`variants` multiplies the respective estimate. No estimate is invented for
model/resolution/duration combinations without listed prices; the dry run marks them as
not available. The actual consumption is shown by `TaskDetail.credits_consumed` and the
summary after the run. Use `--dry-run` before a larger run.
