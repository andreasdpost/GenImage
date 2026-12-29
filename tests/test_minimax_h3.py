import tempfile
import unittest
from pathlib import Path

from genimage.api import mappers
from genimage.models import (
    MINIMAX_H3_IMAGE_MODEL,
    MINIMAX_H3_MODEL,
    MINIMAX_H3_REFERENCE_MODEL,
    MINIMAX_H3_TEXT_MODEL,
    MiniMaxH3Input,
    MiniMaxH3TaskRequest,
    MiniMaxResolution,
)
from genimage.pricing import estimate_video_cost
from genimage.scene import SceneParser, ScenePlanner


class MiniMaxMappingTest(unittest.TestCase):
    def test_text_to_video_body(self):
        request = MiniMaxH3TaskRequest(
            model=MINIMAX_H3_TEXT_MODEL,
            input=MiniMaxH3Input("Run", aspect_ratio="16:9", resolution=MiniMaxResolution.P768),
        )
        self.assertEqual(
            mappers.create_task_request_to_json(request),
            {
                "model": MINIMAX_H3_TEXT_MODEL,
                "input": {"prompt": "Run", "duration": 6, "resolution": "768P", "aspect_ratio": "16:9"},
            },
        )

    def test_reference_body_and_validation(self):
        request = MiniMaxH3TaskRequest(
            model=MINIMAX_H3_REFERENCE_MODEL,
            input=MiniMaxH3Input("Run", reference_image_urls=("https://x/a.png",), aspect_ratio="adaptive"),
        )
        body = mappers.create_task_request_to_json(request)["input"]
        self.assertEqual(body["reference_image_urls"], ["https://x/a.png"])
        for model, kwargs in (
            (MINIMAX_H3_TEXT_MODEL, {}),
            (MINIMAX_H3_TEXT_MODEL, {"aspect_ratio": "16:9", "first_frame_url": "u"}),
            (MINIMAX_H3_IMAGE_MODEL, {}),
            (MINIMAX_H3_IMAGE_MODEL, {"first_frame_url": "u", "aspect_ratio": "16:9"}),
            (MINIMAX_H3_REFERENCE_MODEL, {}),
            (MINIMAX_H3_REFERENCE_MODEL, {"reference_audio_urls": ("a",)}),
        ):
            with self.subTest(model=model, kwargs=kwargs), self.assertRaises(ValueError):
                MiniMaxH3TaskRequest(model=model, input=MiniMaxH3Input("p", **kwargs))
        with self.assertRaises(ValueError):
            MiniMaxH3Input("p", duration=3)


class MiniMaxSceneTest(unittest.TestCase):
    def _plan(self, settings: str, refs: bool = True, prompt: str = "#hero runs."):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "ref.png").write_bytes(b"png")
            ref = "## References\n- #hero: ref.png | the hero\n" if refs else ""
            scene = SceneParser().parse(
                f"## Settings\nmedia_type: video\nmodel: {MINIMAX_H3_MODEL}\n{settings}{ref}# Prompt: Run\n{prompt}\n",
                root / "scene.md",
            )
            return ScenePlanner().plan(scene, root / "output")

    def test_selects_endpoint_by_references(self):
        plan = self._plan("")
        self.assertTrue(plan.is_valid, plan.problems)
        request = plan.items[0].to_video_request(("https://up/ref.png",))
        self.assertEqual(request.model, MINIMAX_H3_REFERENCE_MODEL)
        body = mappers.create_task_request_to_json(request)["input"]
        self.assertEqual(body["aspect_ratio"], "adaptive")
        self.assertEqual(body["resolution"], "768P")

        plan = self._plan("", refs=False, prompt="A dog runs.")
        self.assertTrue(plan.is_valid, plan.problems)
        request = plan.items[0].to_video_request(())
        self.assertEqual(request.model, MINIMAX_H3_TEXT_MODEL)
        self.assertEqual(request.input.aspect_ratio, "16:9")

        plan = self._plan("first_frame: hero\n", prompt="Runs.")
        self.assertTrue(plan.is_valid, plan.problems)
        request = plan.items[0].to_video_request(("https://up/ref.png",))
        self.assertEqual(request.model, MINIMAX_H3_IMAGE_MODEL)
        self.assertNotIn("aspect_ratio", mappers.create_task_request_to_json(request)["input"])

    def test_resolution_and_errors(self):
        self.assertEqual(self._plan("resolution: 2k\n").items[0].video_resolution, MiniMaxResolution.K2)
        self.assertEqual(self._plan("resolution: 768p\n").items[0].video_resolution, MiniMaxResolution.P768)
        self.assertFalse(self._plan("resolution: 720p\n").is_valid)
        self.assertFalse(self._plan("duration: 3\n").is_valid)
        self.assertFalse(self._plan("aspect_ratio: 21:9\nfirst_frame: hero\n", prompt="x").is_valid)
        self.assertFalse(self._plan("aspect_ratio: 4:5\n").is_valid)


class MiniMaxPricingTest(unittest.TestCase):
    def test_cost(self):
        cost = estimate_video_cost(MINIMAX_H3_MODEL, 10, MiniMaxResolution.K2)
        self.assertEqual(cost.credits, 130.0)
        self.assertAlmostEqual(cost.usd, 0.65)
        self.assertEqual(estimate_video_cost(MINIMAX_H3_MODEL, 5, None).credits, 40.0)
        self.assertEqual(estimate_video_cost(MINIMAX_H3_MODEL, 5, "768P", reference_images=7).credits, 48.0)
        self.assertIsNone(estimate_video_cost(MINIMAX_H3_MODEL, 5, "720p"))
