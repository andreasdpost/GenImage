"""Request data models for Nano Banana via ``createTask``."""

from __future__ import annotations

from dataclasses import dataclass, field

from .enums import AspectRatio, Background, OutputFormat, Resolution

NANO_BANANA_PRO_MODEL = "nano-banana-pro"
NANO_BANANA_2_MODEL = "nano-banana-2"
NANO_BANANA_3_MODEL = "nano-banana-3"
IMAGE_MODELS = (NANO_BANANA_PRO_MODEL, NANO_BANANA_2_MODEL, NANO_BANANA_3_MODEL)
MAX_PROMPT_LENGTH = 20_000
MAX_REFERENCE_IMAGES = 8
MAX_BANANA_2_REFERENCE_IMAGES = 10
MAX_BANANA_3_REFERENCE_IMAGES = 14
BANANA_2_ONLY_RATIOS = frozenset({
    AspectRatio.PORTRAIT_1_4, AspectRatio.LANDSCAPE_4_1,
    AspectRatio.PORTRAIT_1_8, AspectRatio.LANDSCAPE_8_1,
})
_REFERENCE_LIMITS = {
    NANO_BANANA_PRO_MODEL: MAX_REFERENCE_IMAGES,
    NANO_BANANA_2_MODEL: MAX_BANANA_2_REFERENCE_IMAGES,
    NANO_BANANA_3_MODEL: MAX_BANANA_3_REFERENCE_IMAGES,
}


def validate_image_input(
    prompt: str,
    image_count: int,
    aspect_ratio: AspectRatio,
    model: str,
    resolution: Resolution | None = None,
    background: Background = Background.AUTO,
) -> None:
    if model not in IMAGE_MODELS:
        raise ValueError(f"invalid image model '{model}'; allowed: {', '.join(IMAGE_MODELS)}")
    if not prompt.strip():
        raise ValueError("prompt must not be empty")
    if len(prompt) > MAX_PROMPT_LENGTH:
        raise ValueError(f"prompt is longer than {MAX_PROMPT_LENGTH} characters")
    limit = _REFERENCE_LIMITS[model]
    if image_count > limit:
        raise ValueError(f"at most {limit} reference images allowed for {model}")
    if model == NANO_BANANA_PRO_MODEL and aspect_ratio in BANANA_2_ONLY_RATIOS:
        raise ValueError(f"aspect_ratio {aspect_ratio.value} is not supported by {model}")
    if resolution is Resolution.R8K and model != NANO_BANANA_3_MODEL:
        raise ValueError(f"resolution 8K is not supported by {model}")
    if background is not Background.AUTO and model != NANO_BANANA_3_MODEL:
        raise ValueError(f"background is not supported by {model}")


@dataclass(frozen=True)
class NanoBananaProInput:
    """The ``input`` block of the request.

    Attributes:
        prompt: Image description, max. 20,000 characters.
        image_urls: Up to 8 reference image URLs (e.g. character reference).
            Must be publicly accessible, typically uploaded via the file
            upload API. Empty = pure text-to-image.
        aspect_ratio: Aspect ratio, default ``1:1``.
        resolution: ``1K``, ``2K`` or ``4K``, default ``1K``.
        output_format: ``png`` or ``jpg``.
    """

    prompt: str
    image_urls: tuple[str, ...] = ()
    aspect_ratio: AspectRatio = AspectRatio.SQUARE
    resolution: Resolution = Resolution.R1K
    output_format: OutputFormat = OutputFormat.PNG

    def __post_init__(self) -> None:
        validate_image_input(
            self.prompt, len(self.image_urls), self.aspect_ratio, NANO_BANANA_PRO_MODEL, self.resolution
        )


@dataclass(frozen=True)
class NanoBanana2Input(NanoBananaProInput):
    """Input for Nano Banana 2 with up to ten reference images."""

    def __post_init__(self) -> None:
        validate_image_input(
            self.prompt, len(self.image_urls), self.aspect_ratio, NANO_BANANA_2_MODEL, self.resolution
        )


@dataclass(frozen=True)
class NanoBanana3Input(NanoBananaProInput):
    """Input for Nano Banana 3: up to 14 reference images, 1K-8K, ``background``.

    ``output_format`` is not accepted by the API and is therefore not sent;
    the file format follows from the result (PNG for ``transparent``).
    """

    background: Background = Background.AUTO

    def __post_init__(self) -> None:
        validate_image_input(
            self.prompt, len(self.image_urls), self.aspect_ratio, NANO_BANANA_3_MODEL,
            self.resolution, self.background,
        )


@dataclass(frozen=True)
class CreateTaskRequest:
    """Complete request body for ``createTask``.

    Attributes:
        input: The model-specific parameters.
        callback_url: Optional URL that kie.ai calls via POST on completion.
        model: ``nano-banana-pro``, ``nano-banana-2`` or ``nano-banana-3``.
    """

    input: NanoBananaProInput | NanoBanana2Input | NanoBanana3Input
    callback_url: str | None = None
    model: str = field(default=NANO_BANANA_PRO_MODEL)

    def __post_init__(self) -> None:
        if self.model in IMAGE_MODELS:
            validate_image_input(
                self.input.prompt, len(self.input.image_urls), self.input.aspect_ratio, self.model,
                self.input.resolution, getattr(self.input, "background", Background.AUTO),
            )
