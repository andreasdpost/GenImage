import tempfile
import unittest
from pathlib import Path

from genimage.api import mappers
from genimage.models import (
    GROK_VIDEO_MODEL,
    GrokKeyframe,
    GrokVideoInput,
    GrokVideoResolution,
    GrokVideoTaskRequest,
)
from genimage.scene import SceneParser, ScenePlanner


class GrokVideoMappingTest(unittest.TestCase):
    def test_serializes_minimal_request(self):
        request = GrokVideoTaskRequest(
            input=GrokVideoInput(prompt="Walk", image_urls=("https://x/a.png",)),
            callback_url="https://x/cb",
        )
        self.assertEqual(
            mappers.create_task_request_to_json(request),
            {
                "model": GROK_VIDEO_MODEL,
                "callBackUrl": "https://x/cb",
                "input": {
                    "image_urls": ["https://x/a.png"],
                    "aspect_ratio": "auto",
                    "resolution": "480p",
                    "duration": 8,
                    "prompt": "Walk",
                },
            },
        )

    def test_serializes_optional_fields(self):
        request = GrokVideoTaskRequest(
            input=GrokVideoInput(
                image_urls=("https://x/a.png",),
                resolution=GrokVideoResolution.P720,
                duration=10,
                last_frame_url=None,
                keyframes=(GrokKeyframe("https://x/k.png", 5),),
                enable_audio=False,
            )
        )
        body = mappers.create_task_request_to_json(request)["input"]
        self.assertEqual(body["keyframes"], [{"url": "https://x/k.png", "timestamp_s": 5}])
        self.assertIs(body["enable_audio"], False)
        self.assertNotIn("prompt", body)


class GrokVideoValidationTest(unittest.TestCase):
    def test_accepts_seven_images(self):
        GrokVideoInput(image_urls=("https://x/a.png",) * 7)

    def test_rejects_invalid_values(self):
        url = ("https://x/a.png",)
        for kwargs in (
            {"image_urls": ()},
            {"image_urls": url * 8},
            {"image_urls": url, "duration": 16},
            {"image_urls": url, "aspect_ratio": "21:9"},
            {"image_urls": url, "prompt": "x" * 4097},
            {"image_urls": url, "last_frame_url": "https://x/l.png"},
            {"image_urls": url, "keyframes": (GrokKeyframe("u", 8),)},
            {"image_urls": url, "keyframes": (GrokKeyframe("u", 2), GrokKeyframe("v", 2))},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                GrokVideoInput(**kwargs)


class GrokVideoSceneTest(unittest.TestCase):
    def _plan(self, settings: str, with_ref: bool = True):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "ref.png").write_bytes(b"png")
            refs = "## References\n- #hero: ref.png | the hero\n" if with_ref else ""
            prompt = "#hero runs." if with_ref else "A dog runs."
            scene = SceneParser().parse(
                f"## Settings\nmedia_type: video\nmodel: {GROK_VIDEO_MODEL}\n{settings}{refs}# Prompt: Run\n{prompt}\n",
                root / "scene.md",
            )
            return ScenePlanner().plan(scene, root / "output")

    def test_plans_defaults_and_builds_request(self):
        plan = self._plan("")
        self.assertTrue(plan.is_valid, plan.problems)
        item = plan.items[0]
        self.assertEqual(item.video_model, GROK_VIDEO_MODEL)
        self.assertEqual(item.video_duration, 8)
        request = item.to_video_request(("https://up/ref.png",))
        self.assertIsInstance(request, GrokVideoTaskRequest)
        body = mappers.create_task_request_to_json(request)["input"]
        self.assertEqual(body["resolution"], "720p")
        self.assertEqual(body["aspect_ratio"], "auto")

    def test_plans_explicit_resolution_and_duration(self):
        for value in ("480p", "720p", "1080p"):
            plan = self._plan(f"resolution: {value}\nduration: 5\n")
            self.assertTrue(plan.is_valid, plan.problems)
            self.assertEqual(plan.items[0].video_resolution.value, value)
            self.assertEqual(plan.items[0].video_duration, 5)

    def test_rejects_bad_scenes(self):
        self.assertFalse(self._plan("resolution: 4k\n").is_valid)
        self.assertFalse(self._plan("aspect_ratio: 21:9\n").is_valid)
        self.assertFalse(self._plan("", with_ref=False).is_valid)
