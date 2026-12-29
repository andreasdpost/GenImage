"""Generates a Veo video from a reference image and a video prompt.

Requires ``KIE_API_KEY`` and consumes credits. Example:
    python examples/generate_reference_video.py examples/references/character.png --out output
"""

from __future__ import annotations

import argparse
from pathlib import Path

from genimage import KieClientFactory, KieConfig
from genimage.models import (
    Veo3Input,
    Veo3TaskRequest,
    VeoGenerationType,
    VeoModel,
)

DEFAULT_PROMPT = (
    "The character from the reference image walks slowly along a rain-soaked "
    "futuristic street at night. Camera moves from front to back, "
    "natural movement, cinematic lighting and realistic details."
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "reference",
        type=Path,
        help="Local reference image, e.g. character.png",
    )
    parser.add_argument(
        "--prompt",
        default=DEFAULT_PROMPT,
        help="Video prompt for Veo",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("output"),
        help="Local output directory",
    )
    parser.add_argument(
        "--model",
        choices=[model.value for model in VeoModel],
        default=VeoModel.LITE.value,
        help="Veo tier within the KIE model",
    )
    parser.add_argument(
        "--ratio",
        choices=("16:9", "9:16"),
        default="16:9",
        help="Video aspect ratio",
    )
    args = parser.parse_args()

    if not args.reference.is_file():
        parser.error(f"Reference image not found: {args.reference}")

    factory = KieClientFactory(KieConfig.from_env())

    # Veo needs public image URLs, so local images are first uploaded
    # via the separate file upload endpoint.
    uploaded = factory.file_upload_client().upload_file(args.reference)

    request = Veo3TaskRequest(
        input=Veo3Input(
            prompt=args.prompt,
            image_urls=(uploaded.download_url,),
            model=VeoModel(args.model),
            aspect_ratio=args.ratio,
            duration=8,
            generation_type=VeoGenerationType.REFERENCE_2_VIDEO,
        )
    )

    result = factory.veo_video_generator().generate(
        request=request,
        output_dir=args.out,
        file_stem="reference_video",
    )

    print(f"Task: {result.task.task_id}")
    print(f"Credits: {result.task.credits_consumed}")
    for file in result.files:
        print(f"Video saved: {file}")


if __name__ == "__main__":
    main()


