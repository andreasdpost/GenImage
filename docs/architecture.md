# Architecture

```
src/genimage/
├── config.py            KieConfig          – API key & URLs (from environment)
├── errors.py            KieError, KieApiError, TaskFailedError, TaskTimeoutError
├── factory.py           KieClientFactory   – wires everything together (composition root)
├── pricing.py           estimate_credits   – cost estimate for the dry run
├── models/                                 – pure data models, no logic except validation
│   ├── enums.py         AspectRatio, Resolution, OutputFormat, TaskState
│   ├── image_request.py NanoBananaProInput, CreateTaskRequest
│   ├── generation_job.py GenerationJob     – prompt + local reference images
│   ├── video_request.py   Veo and Gemini Omni video requests
│   ├── task.py          CreatedTask, TaskDetail
│   └── upload.py        UploadedFile
├── api/                                    – one client per endpoint group
│   ├── transport.py     HttpTransport      – HTTP, auth, evaluation of "code"
│   ├── mappers.py       functions          – dataclass ⇄ JSON
│   ├── jobs_client.py   JobsClient         – createTask, recordInfo
│   ├── file_upload_client.py FileUploadClient
│   └── account_client.py AccountClient     – credits
├── scene/                                  – Markdown scenes (no API)
│   ├── models.py        Scene, ScenePrompt, SceneSettings
│   ├── parser.py        SceneParser        – Markdown → Scene
│   ├── references.py    ReferenceResolver  – #name → description (reference image N)
│   └── planner.py       ScenePlanner       – Scene → BatchPlan (style + prompt, validation)
├── services/                               – application logic
│   ├── task_poller.py   TaskPoller         – wait until success/fail
│   ├── image_downloader.py ImageDownloader – result URL → file
│   ├── rate_limiter.py  SlidingWindowRateLimiter – 20 requests / 10 s
│   ├── task_submitter.py TaskSubmitter     – createTask with limit + retry on 429
│   ├── reference_uploader.py ReferenceUploader – upload each file only once
│   ├── batch_runner.py  BatchRunner        – execute a BatchPlan
│   ├── video_batch_runner.py VideoBatchRunner – video batch for Veo and Gemini
│   ├── dry_run_report.py DryRunReport      – BatchPlan as text
│   ├── character_image_generator.py CharacterImageGenerator – single image
│   └── video_generator.py VeoVideoGenerator, GeminiOmniVideoGenerator
└── cli.py               genimage-scene     – command line
```

## Responsibilities (single responsibility)

| Class | Single task | Knows nothing about |
|---|---|---|
| `HttpTransport` | Send HTTP request, evaluate error envelope | Models, endpoints |
| `mappers` | JSON field names ⇄ dataclass fields | HTTP |
| `JobsClient` | Call the `createTask`/`recordInfo` endpoints | Polling, files |
| `FileUploadClient` | Upload files | Tasks |
| `TaskPoller` | Wait for final state, timeout | HTTP details |
| `ImageDownloader` | Save URL to disk | kie.ai |
| `CharacterImageGenerator` | One image: run the steps in order | HTTP, JSON |
| `SceneParser` | Read Markdown | API, file system apart from the .md |
| `ReferenceResolver` | Find `#name`, number it, rewrite text | Files, API |
| `ScenePlanner` | Prepend style, resolve settings, check reference files | API |
| `SlidingWindowRateLimiter` | Keep the pace | kie.ai |
| `TaskSubmitter` | Create task, retry on 429 | Upload, polling |
| `ReferenceUploader` | Upload with per-run cache | Tasks |
| `BatchRunner` | Execute plan in two phases, isolate errors | Markdown, HTTP |
| `DryRunReport` | Render plan as text | HTTP |
| `KieClientFactory` | Create and connect objects | Flow |

## No dictionaries in the data model

All data in the program is `@dataclass(frozen=True)`, with enums for fixed value ranges.
`dict` only appears in `api/mappers.py` and `api/transport.py`, i.e. exactly where JSON
goes over the network.

## Flow: prompt + character reference → image

```
CharacterImageGenerator.generate(job, output_dir)
 1. FileUploadClient.upload_file(figur.png)     → UploadedFile.download_url  (valid 24 h)
 2. job.to_request(urls)                       → CreateTaskRequest
 3. JobsClient.create_task(request)             → CreatedTask.task_id
 4. TaskPoller.wait_for_success(task_id)        → TaskDetail.result_urls      (polls recordInfo)
 5. ImageDownloader.download(url, output_dir)   → output/<task_id>_0.png
```

## Flow: batch (scene)

```
genimage-scene szene.md [--dry-run]
 1. SceneParser.parse_file          → Scene                (format error: abort with line number)
 2. ScenePlanner.plan               → BatchPlan            (items + problems + warnings, no network)
      per prompt: style + text → ReferenceResolver.resolve → prompt with "(reference image N)" + image list
 3a. --dry-run: DryRunReport.render → text output          (no API key needed)
  3b. otherwise: BatchRunner.run(plan) for images or VideoBatchRunner.run(plan) for videos
      Phase 1 per prompt × variant: ReferenceUploader.urls_for → model-specific request → TaskSubmitter.submit
      Phase 2 per task:   TaskPoller.wait_for_success → downloader
```

The dry run and the real run use the same `BatchPlan`. What the dry run shows is
exactly what gets sent.

## Extensibility

- **Another model**: new input dataclass + mapper; `JobsClient`, `TaskPoller`,
  `TaskSubmitter` and the downloader can be shared and reused.
- **Callback instead of polling**: a new class next to `TaskPoller` that returns the same `TaskDetail`.
- **Tests**: all services receive their dependencies via the constructor and can be tested
  with fakes (see `tests/test_services.py`).
