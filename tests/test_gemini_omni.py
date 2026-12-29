import tempfile
import unittest
from pathlib import Path
from typing import cast

import requests

from genimage.api import FileUploadClient, JobsClient, mappers
from genimage.models import (
    GEMINI_OMNI_MODEL,
    CreatedTask,
    GeminiOmniInput,
    GeminiOmniResolution,
    GeminiOmniTaskRequest,
    TaskDetail,
    TaskState,
    UploadedFile,
)
from genimage.scene import SceneParser, ScenePlanner
from genimage.services import (
    ImageDownloader,
    ReferenceUploader,
    SlidingWindowRateLimiter,
    TaskPoller,
    TaskSubmitter,
    VideoBatchRunner,
)


class GeminiOmniMappingTest(unittest.TestCase):
    def test_serializes_generation_request(self):
        request = GeminiOmniTaskRequest(
            input=GeminiOmniInput(
                prompt="A cinematic scene",
                duration=8,
                aspect_ratio="9:16",
                resolution=GeminiOmniResolution.P1080,
                seeds=12345,
                image_urls=("https://example.test/ref.png",),
                character_ids=("character_01",),
            ),
            callback_url="https://example.test/callback",
        )

        self.assertEqual(
            mappers.create_task_request_to_json(request),
            {
                "model": GEMINI_OMNI_MODEL,
                "callBackUrl": "https://example.test/callback",
                "input": {
                    "prompt": "A cinematic scene",
                    "aspect_ratio": "9:16",
                    "resolution": "1080p",
                    "duration": 8,
                    "seeds": 12345,
                    "image_urls": ["https://example.test/ref.png"],
                    "character_ids": ["character_01"],
                },
            },
        )

    def test_video_edit_omits_duration_and_empty_media(self):
        body = mappers.create_task_request_to_json(
            GeminiOmniTaskRequest(
                GeminiOmniInput(
                    prompt="Make the lighting warmer",
                    video_list=("https://example.test/input.mp4",),
                )
            )
        )

        self.assertEqual(body["input"]["video_list"], ["https://example.test/input.mp4"])
        self.assertNotIn("duration", body["input"])
        self.assertNotIn("image_urls", body["input"])
        self.assertNotIn("character_ids", body["input"])

    def test_serializes_first_and_last_frame_mode(self):
        body = mappers.create_task_request_to_json(
            GeminiOmniTaskRequest(
                GeminiOmniInput(
                    prompt="Transition smoothly",
                    duration=10,
                    first_frame_url="https://example.test/first.png",
                    last_frame_url="https://example.test/last.png",
                )
            )
        )
        self.assertEqual(body["input"]["first_frame_url"], "https://example.test/first.png")
        self.assertEqual(body["input"]["last_frame_url"], "https://example.test/last.png")
        self.assertEqual(body["input"]["duration"], 10)


class GeminiOmniValidationTest(unittest.TestCase):
    def test_duration_boundaries_for_text_and_first_frame(self):
        for duration in (3, 15):
            GeminiOmniInput("prompt", duration=duration)
            GeminiOmniInput("prompt", duration=duration, first_frame_url="https://x/first.png")
        for duration in (2, 16):
            with self.subTest(duration=duration), self.assertRaises(ValueError):
                GeminiOmniInput("prompt", duration=duration)

    def test_first_and_last_frame_duration_limit(self):
        GeminiOmniInput(
            "prompt", duration=10, first_frame_url="https://x/first.png", last_frame_url="https://x/last.png"
        )
        with self.assertRaisesRegex(ValueError, "3 and 10"):
            GeminiOmniInput(
                "prompt", duration=11, first_frame_url="https://x/first.png", last_frame_url="https://x/last.png"
            )

    def test_rejects_invalid_modes_and_quota(self):
        cases = (
            {"prompt": "p", "last_frame_url": "https://x/last.png", "duration": 5},
            {"prompt": "p", "duration": 5, "first_frame_url": "https://x/first.png", "image_urls": ("https://x/ref.png",)},
            {"prompt": "p", "duration": 5, "image_urls": tuple(f"https://x/{n}.png" for n in range(6)), "video_list": ("https://x/v.mp4",)},
            {"prompt": "p", "duration": 5, "seeds": 9999},
            {"prompt": "p", "duration": 5, "video_list": ("https://x/a.mp4", "https://x/b.mp4")},
        )
        for values in cases:
            with self.subTest(values=values), self.assertRaises(ValueError):
                GeminiOmniInput(**values)

    def test_video_edit_allows_image_references_within_quota(self):
        request = GeminiOmniInput(
            prompt="Edit the clip",
            video_list=("https://x/input.mp4",),
            image_urls=tuple(f"https://x/{n}.png" for n in range(5)),
        )
        self.assertIsNone(request.duration)


class GeminiOmniSceneTest(unittest.TestCase):
    def test_plans_gemini_video_and_maps_reference_url(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "ref.png").write_bytes(b"png")
            scene = SceneParser().parse(
                "## Settings\n"
                "media_type: video\n"
                f"model: {GEMINI_OMNI_MODEL}\n"
                "resolution: 1080p\n"
                "duration: 12\n"
                "## References\n"
                "- #hero: ref.png | the hero\n"
                "# Prompt: Run\n"
                "#hero runs through a forest.\n",
                root / "scene.md",
            )
            plan = ScenePlanner().plan(scene, root / "output")

        self.assertTrue(plan.is_valid, plan.problems)
        item = plan.items[0]
        self.assertEqual(item.video_model, GEMINI_OMNI_MODEL)
        self.assertEqual(item.video_duration, 12)
        self.assertEqual(item.video_resolution, GeminiOmniResolution.P1080)
        request = item.to_video_request(("https://upload.test/ref.png",))
        self.assertIsInstance(request, GeminiOmniTaskRequest)
        body = mappers.create_task_request_to_json(request)
        self.assertEqual(body["input"]["resolution"], "1080p")
        self.assertEqual(body["input"]["aspect_ratio"], "16:9")
        self.assertEqual(body["input"]["image_urls"], ["https://upload.test/ref.png"])

    def test_rejects_veo_duration_outside_its_model_limits(self):
        scene = SceneParser().parse(
            "## Settings\nmedia_type: video\nmodel: veo3_fast\n"
            "aspect_ratio: 16:9\nduration: 12\n# Prompt: Run\nA dog runs.\n",
            Path("scene.md"),
        )
        plan = ScenePlanner().plan(scene, Path("out"))
        self.assertFalse(plan.is_valid)
        self.assertIn("Veo duration", plan.problems[0].message)

    def test_maps_gemini_4k_resolution(self):
        scene = SceneParser().parse(
            f"## Settings\nmedia_type: video\nmodel: {GEMINI_OMNI_MODEL}\n"
            "resolution: 4k\n# Prompt: Detail\nA detailed landscape.\n",
            Path("scene.md"),
        )
        plan = ScenePlanner().plan(scene, Path("out"))
        self.assertTrue(plan.is_valid, plan.problems)
        self.assertEqual(plan.items[0].video_resolution, GeminiOmniResolution.K4)

    def test_video_batch_runner_submits_gemini_request(self):
        class FakeJobs:
            def __init__(self):
                self.requests = []

            def create_task(self, request):
                self.requests.append(request)
                return CreatedTask("gemini-task")

            def get_task(self, task_id):
                return TaskDetail(
                    task_id, GEMINI_OMNI_MODEL, TaskState.SUCCESS,
                    result_urls=("https://example.test/generated.mp4",),
                )

        class FakeUploadClient:
            def upload_file(self, path):
                return UploadedFile(path.name, "", f"https://upload.test/{path.name}", 3, "image/png")

        class FakeDownloader:
            def download_video(self, url, target_dir, file_stem):
                return target_dir / f"{file_stem}.mp4"

        scene = SceneParser().parse(
            f"## Settings\nmedia_type: video\nmodel: {GEMINI_OMNI_MODEL}\n"
            "# Prompt: Rain\nA cinematic rainy street.\n",
            Path("scene.md"),
        )
        plan = ScenePlanner().plan(scene, Path("out"))
        jobs = FakeJobs()
        runner = VideoBatchRunner(
            uploader=ReferenceUploader(cast(FileUploadClient, FakeUploadClient())),
            submitter=TaskSubmitter(cast(JobsClient, jobs), SlidingWindowRateLimiter(max_requests=100)),
            poller=TaskPoller(cast(JobsClient, jobs), sleep=lambda _: None),
            downloader=cast(ImageDownloader, FakeDownloader()),
            log=lambda _: None,
        )

        result = runner.run(plan)[0]

        self.assertTrue(result.succeeded)
        self.assertIsInstance(jobs.requests[0], GeminiOmniTaskRequest)
        self.assertEqual(jobs.requests[0].model, GEMINI_OMNI_MODEL)
        self.assertEqual(result.files[0].suffix, ".mp4")


class VideoDownloadTest(unittest.TestCase):
    def test_uses_mp4_suffix_when_result_url_has_no_extension(self):
        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return None

            def raise_for_status(self):
                return None

            def iter_content(self, chunk_size):
                return iter((b"video",))

        class FakeSession:
            def get(self, url, stream, timeout):
                return FakeResponse()

        with tempfile.TemporaryDirectory() as tmp:
            path = ImageDownloader(session=cast(requests.Session, FakeSession())).download_video(
                "https://example.test/result", Path(tmp), "generated"
            )
            self.assertEqual(path.name, "generated.mp4")
            self.assertEqual(path.read_bytes(), b"video")


if __name__ == "__main__":
    unittest.main()
