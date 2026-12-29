"""Builds a Nano Banana Pro request and prints the JSON body without sending it.

No API key required. Usage:
    python examples/prepare_request.py
"""

import json

from genimage.api.mappers import create_task_request_to_json
from genimage.models import AspectRatio, CreateTaskRequest, NanoBananaProInput, Resolution

request = CreateTaskRequest(
    input=NanoBananaProInput(
        prompt="The character from the reference image sits in a café in Paris, cinematic look, warm evening light",
        image_urls=("https://example.com/character.png",),
        aspect_ratio=AspectRatio.LANDSCAPE_16_9,
        resolution=Resolution.R2K,
    )
)

print("POST https://api.kie.ai/api/v1/jobs/createTask")
print("Authorization: Bearer $KIE_API_KEY")
print(json.dumps(create_task_request_to_json(request), indent=2, ensure_ascii=False))
