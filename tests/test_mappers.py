import json
import unittest

from genimage.api import mappers
from genimage.models import (
    AspectRatio,
    Background,
    CreateTaskRequest,
    NanoBanana2Input,
    NanoBanana3Input,
    NanoBananaProInput,
    OutputFormat,
    Resolution,
    TaskState,
)


class CreateTaskRequestMappingTest(unittest.TestCase):
    def test_serializes_all_fields_in_api_format(self):
        request = CreateTaskRequest(
            input=NanoBananaProInput(
                prompt="hero",
                image_urls=("https://x/a.png",),
                aspect_ratio=AspectRatio.LANDSCAPE_16_9,
                resolution=Resolution.R4K,
                output_format=OutputFormat.JPG,
            ),
            callback_url="https://cb",
        )

        self.assertEqual(
            mappers.create_task_request_to_json(request),
            {
                "model": "nano-banana-pro",
                "callBackUrl": "https://cb",
                "input": {
                    "prompt": "hero",
                    "image_input": ["https://x/a.png"],
                    "aspect_ratio": "16:9",
                    "resolution": "4K",
                    "output_format": "jpg",
                },
            },
        )

    def test_omits_callback_when_not_set(self):
        body = mappers.create_task_request_to_json(CreateTaskRequest(NanoBananaProInput("hero")))
        self.assertNotIn("callBackUrl", body)

    def test_serializes_banana_2_with_ten_references(self):
        urls = tuple(f"https://x/{i}.png" for i in range(10))
        request = CreateTaskRequest(
            NanoBanana2Input("hero", urls, AspectRatio.PORTRAIT_1_4, Resolution.R2K, OutputFormat.JPG),
            model="nano-banana-2",
        )
        self.assertEqual(mappers.create_task_request_to_json(request), {
            "model": "nano-banana-2",
            "input": {
                "prompt": "hero", "image_input": list(urls), "aspect_ratio": "1:4",
                "resolution": "2K", "output_format": "jpg",
            },
        })

    def test_serializes_banana_3_with_background_and_without_output_format(self):
        urls = tuple(f"https://x/{i}.png" for i in range(14))
        request = CreateTaskRequest(
            NanoBanana3Input("hero", urls, AspectRatio.LANDSCAPE_8_1, Resolution.R8K, background=Background.TRANSPARENT),
            model="nano-banana-3",
        )
        self.assertEqual(mappers.create_task_request_to_json(request), {
            "model": "nano-banana-3",
            "input": {
                "prompt": "hero", "image_input": list(urls), "aspect_ratio": "8:1",
                "resolution": "8K", "background": "transparent",
            },
        })

    def test_rejects_8k_and_background_for_older_models(self):
        with self.assertRaisesRegex(ValueError, "8K"):
            NanoBanana2Input("hero", resolution=Resolution.R8K)
        with self.assertRaisesRegex(ValueError, "at most 14"):
            NanoBanana3Input("hero", tuple(str(i) for i in range(15)))

    def test_rejects_banana_2_input_with_incompatible_pro_model(self):
        with self.assertRaisesRegex(ValueError, "at most 8"):
            CreateTaskRequest(NanoBanana2Input("hero", tuple(str(i) for i in range(9))))


class TaskDetailMappingTest(unittest.TestCase):
    def test_parses_nested_result_json(self):
        detail = mappers.task_detail_from_json(
            {
                "taskId": "t1",
                "model": "nano-banana-pro",
                "state": "success",
                "resultJson": json.dumps({"resultUrls": ["https://x/out.png"]}),
                "failCode": "",
                "failMsg": "",
                "creditsConsumed": 18,
                "completeTime": 1698765432000,
            }
        )
        self.assertEqual(detail.state, TaskState.SUCCESS)
        self.assertEqual(detail.result_urls, ("https://x/out.png",))
        self.assertIsNone(detail.fail_code)
        self.assertEqual(detail.completed_at.year, 2023)

    def test_pending_task_has_no_results(self):
        detail = mappers.task_detail_from_json({"taskId": "t1", "state": "generating", "resultJson": None})
        self.assertEqual(detail.result_urls, ())
        self.assertFalse(detail.state.is_final)


class InputValidationTest(unittest.TestCase):
    def test_rejects_empty_prompt(self):
        with self.assertRaises(ValueError):
            NanoBananaProInput(prompt="  ")

    def test_rejects_more_than_eight_reference_images(self):
        with self.assertRaises(ValueError):
            NanoBananaProInput(prompt="x", image_urls=tuple(f"https://x/{i}" for i in range(9)))


if __name__ == "__main__":
    unittest.main()
