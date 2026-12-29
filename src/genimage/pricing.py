"""Rough cost estimates for the supported KIE models.

Nano Banana Pro: 1K is measured (Oct 2026: 18 credits). 2K/4K come from the
kie.ai pricing page and have not been verified independently. Nano Banana 2:
rates as provided by the project maintainer. Prices may change.
Video rates are based on prices provided by the project maintainer.
Combinations that are not covered are deliberately not extrapolated.
Actual consumption is reported by ``TaskDetail.credits_consumed``.
"""

from dataclasses import dataclass

from .models import (
    GEMINI_OMNI_MODEL,
    NANO_BANANA_2_MODEL,
    NANO_BANANA_3_MODEL,
    NANO_BANANA_PRO_MODEL,
    GeminiOmniResolution,
    GrokVideoResolution,
    GROK_VIDEO_MODEL,
    MINIMAX_H3_MODEL,
    MINIMAX_H3_MODELS,
    MiniMaxResolution,
    Resolution,
    VeoModel,
)

GEMINI_OMNI_720P_CREDITS_PER_SECOND = 9.0
GEMINI_OMNI_720P_USD_PER_SECOND = 0.045
USD_PER_CREDIT = 0.005
GROK_VIDEO_CREDITS_PER_SECOND = {"480p": 2.4, "720p": 4.5, "1080p": 8.0}
MINIMAX_H3_CREDITS_PER_SECOND = {"768P": 8.0, "2K": 13.0}
MINIMAX_H3_FREE_IMAGES = 5
MINIMAX_H3_CREDITS_PER_EXTRA_IMAGE = 4.0
VEO_8_SECOND_PRICES = {
    VeoModel.LITE.value: (30.0, 0.15),
    VeoModel.FAST.value: (60.0, 0.30),
}

ESTIMATED_CREDITS_PER_IMAGE = {
    Resolution.R1K: 18.0,
    Resolution.R2K: 18.0,
    Resolution.R4K: 24.0,
}
BANANA_2_CREDITS_PER_IMAGE = {
    Resolution.R1K: 8.0,
    Resolution.R2K: 12.0,
    Resolution.R4K: 18.0,
}
BANANA_3_CREDITS_PER_IMAGE = {
    Resolution.R1K: 4.0,
    Resolution.R2K: 6.0,
    Resolution.R4K: 9.0,
    Resolution.R8K: 18.0,
}


def credits_to_usd(credits: float) -> float:
    """Approximate dollar value without top-up bonus or individual discounts."""
    return credits * USD_PER_CREDIT


def estimate_credits(
    resolution: Resolution, images: int = 1, model: str = NANO_BANANA_PRO_MODEL
) -> float | None:
    prices = {
        NANO_BANANA_PRO_MODEL: ESTIMATED_CREDITS_PER_IMAGE,
        NANO_BANANA_2_MODEL: BANANA_2_CREDITS_PER_IMAGE,
        NANO_BANANA_3_MODEL: BANANA_3_CREDITS_PER_IMAGE,
    }.get(model)
    if prices is None:
        return None
    return prices[resolution] * images


@dataclass(frozen=True)
class VideoCostEstimate:
    """Estimated credits and USD for a video task or block of variants."""

    credits: float
    usd: float


def estimate_video_cost(
    model: str | VeoModel | None,
    duration_seconds: int | None,
    resolution: str | GeminiOmniResolution | GrokVideoResolution | MiniMaxResolution | None = None,
    videos: int = 1,
    reference_images: int = 0,
) -> VideoCostEstimate | None:
    """Estimates known video rates; unknown combinations return ``None``."""
    if model is None or duration_seconds is None or duration_seconds <= 0 or videos <= 0:
        return None
    model_name = model.value if isinstance(model, VeoModel) else model
    resolution_name = (
        resolution.value
        if isinstance(resolution, (GeminiOmniResolution, GrokVideoResolution, MiniMaxResolution))
        else resolution
    )

    if model_name == MINIMAX_H3_MODEL or model_name in MINIMAX_H3_MODELS:
        rate = MINIMAX_H3_CREDITS_PER_SECOND.get(resolution_name or "768P")
        if rate is None:
            return None
        extra_images = max(0, reference_images - MINIMAX_H3_FREE_IMAGES)
        credits = (rate * duration_seconds + MINIMAX_H3_CREDITS_PER_EXTRA_IMAGE * extra_images) * videos
        return VideoCostEstimate(credits=credits, usd=credits_to_usd(credits))

    if model_name == GROK_VIDEO_MODEL:
        rate = GROK_VIDEO_CREDITS_PER_SECOND.get(resolution_name or "480p")
        if rate is None:
            return None
        credits = rate * duration_seconds * videos
        return VideoCostEstimate(credits=credits, usd=credits_to_usd(credits))

    if model_name == GEMINI_OMNI_MODEL:
        if resolution_name not in (None, "720p"):
            return None
        credits = GEMINI_OMNI_720P_CREDITS_PER_SECOND * duration_seconds * videos
        usd = GEMINI_OMNI_720P_USD_PER_SECOND * duration_seconds * videos
        return VideoCostEstimate(credits=credits, usd=usd)

    price = VEO_8_SECOND_PRICES.get(model_name)
    if price is None or duration_seconds != 8:
        return None
    credits, usd = price
    return VideoCostEstimate(credits=credits * videos, usd=usd * videos)
