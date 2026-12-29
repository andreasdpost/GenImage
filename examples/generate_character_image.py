"""Complete flow: upload reference image, generate, download result.

Requires ``KIE_API_KEY`` and consumes credits. Usage:
    python examples/generate_character_image.py "Prompt ..." path/to/character.png --ratio 16:9 --resolution 2K
"""

import argparse
from pathlib import Path

from genimage import KieClientFactory, KieConfig
from genimage.models import AspectRatio, Resolution
from genimage.models import GenerationJob


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prompt")
    parser.add_argument("reference", nargs="*", type=Path, help="Character reference image(s)")
    parser.add_argument("--ratio", default=AspectRatio.SQUARE.value, choices=[a.value for a in AspectRatio])
    parser.add_argument("--resolution", default=Resolution.R1K.value, choices=[r.value for r in Resolution])
    parser.add_argument("--out", type=Path, default=Path("output"))
    args = parser.parse_args()

    generator = KieClientFactory(KieConfig.from_env()).character_image_generator()
    job = GenerationJob(
        prompt=args.prompt,
        reference_images=tuple(args.reference),
        aspect_ratio=AspectRatio(args.ratio),
        resolution=Resolution(args.resolution),
    )
    result = generator.generate(job, args.out)
    print(f"Task {result.task.task_id}: {result.task.credits_consumed} Credits")
    for file in result.files:
        print(f"Saved: {file}")


if __name__ == "__main__":
    main()
