import unittest

from genimage.api import mappers
from genimage.models import Veo3Input, Veo3TaskRequest, VeoGenerationType, VeoModel


class VeoMappingTest(unittest.TestCase):
    def test_serializes_veo_request(self):
        request = Veo3TaskRequest(
            input=Veo3Input(
                prompt="A dog playing in a park",
                image_urls=("https://x/first.png", "https://x/last.png"),
                model=VeoModel.LITE,
                generation_type=VeoGenerationType.FIRST_AND_LAST_FRAMES_2_VIDEO,
                duration=6,
                watermark="GenImage",
                enable_translation=True,
            ),
            callback_url="https://example.test/callback",
        )

        self.assertEqual(
            mappers.create_task_request_to_json(request),
            {
                "model": "veo-3-1",
                "callBackUrl": "https://example.test/callback",
                "input": {
                    "prompt": "A dog playing in a park",
                    "image_urls": ["https://x/first.png", "https://x/last.png"],
                    "model": "veo3_lite",
                    "aspect_ratio": "16:9",
                    "duration": 6,
                    "generation_type": "FIRST_AND_LAST_FRAMES_2_VIDEO",
                    "watermark": "GenImage",
                    "enable_translation": True,
                },
            },
        )

    def test_omits_optional_fields(self):
        body = mappers.create_task_request_to_json(Veo3TaskRequest(Veo3Input("scene")))
        self.assertNotIn("duration", body["input"])
        self.assertNotIn("callBackUrl", body)


class VeoValidationTest(unittest.TestCase):
    def test_reference_mode_requires_images(self):
        with self.assertRaises(ValueError):
            Veo3Input("scene", generation_type=VeoGenerationType.REFERENCE_2_VIDEO)

    def test_reference_mode_only_supports_eight_seconds(self):
        with self.assertRaises(ValueError):
            Veo3Input(
                "scene",
                image_urls=("https://x/ref.png",),
                generation_type=VeoGenerationType.REFERENCE_2_VIDEO,
                duration=6,
            )


if __name__ == "__main__":
    unittest.main()

