"""A generation job to run, with local reference images."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .enums import AspectRatio, Background, OutputFormat, Resolution
from .image_request import (
    NANO_BANANA_2_MODEL,
    NANO_BANANA_3_MODEL,
    NANO_BANANA_PRO_MODEL,
    CreateTaskRequest,
    NanoBanana2Input,
    NanoBanana3Input,
    NanoBananaProInput,
    validate_image_input,
)


@dataclass(frozen=True)
class GenerationJob:
    """What should be generated.

    Unlike ``NanoBananaProInput``, the job contains *local paths*; the URLs
    are only created during upload.

    Attributes:
        prompt: Full prompt (including global style instructions).
        reference_images: Local reference images in the order in which the
            prompt refers to them (#1, #2, ...). Max. 8 for Pro, 10 for Banana 2.
        aspect_ratio / resolution / output_format: see ``NanoBananaProInput``.
        model: Image model; default ``nano-banana-pro``.
    """

    prompt: str
    reference_images: tuple[Path, ...] = ()
    aspect_ratio: AspectRatio = AspectRatio.SQUARE
    resolution: Resolution = Resolution.R1K
    output_format: OutputFormat = OutputFormat.PNG
    model: str = NANO_BANANA_PRO_MODEL
    background: Background = Background.AUTO

    def __post_init__(self) -> None:
        validate_image_input(
            self.prompt, len(self.reference_images), self.aspect_ratio, self.model,
            self.resolution, self.background,
        )

    def to_request(self, image_urls: tuple[str, ...]) -> CreateTaskRequest:
        """Builds the API request once the reference images have been uploaded.

        ``image_urls`` must have the same order as ``reference_images``.
        """
        fields = dict(
            prompt=self.prompt,
            image_urls=image_urls,
            aspect_ratio=self.aspect_ratio,
            resolution=self.resolution,
            output_format=self.output_format,
        )
        if self.model == NANO_BANANA_3_MODEL:
            task_input = NanoBanana3Input(**fields, background=self.background)
        elif self.model == NANO_BANANA_2_MODEL:
            task_input = NanoBanana2Input(**fields)
        else:
            task_input = NanoBananaProInput(**fields)
        return CreateTaskRequest(input=task_input, model=self.model)
