from pathlib import Path

from genimage.models import (
    GEMINI_OMNI_MODEL, NANO_BANANA_2_MODEL, NANO_BANANA_3_MODEL, NANO_BANANA_PRO_MODEL,
    GeminiOmniResolution, Resolution, VeoModel,
)
from genimage.pricing import credits_to_usd, estimate_credits, estimate_video_cost
from genimage.scene import SceneParser, ScenePlanner
from genimage.services import DryRunReport


def test_credits_to_usd_uses_standard_credit_price():
    assert credits_to_usd(0) == 0
    assert credits_to_usd(8) == 0.04
    assert credits_to_usd(72) == 0.36


def test_image_model_prices_and_variants():
    for resolution, credits in ((Resolution.R1K, 8), (Resolution.R2K, 12), (Resolution.R4K, 18)):
        assert estimate_credits(resolution, model=NANO_BANANA_2_MODEL) == credits
        assert estimate_credits(resolution, images=3, model=NANO_BANANA_2_MODEL) == credits * 3
    assert estimate_credits(Resolution.R1K, model=NANO_BANANA_PRO_MODEL) == 18
    assert estimate_credits(Resolution.R2K, model=NANO_BANANA_PRO_MODEL) == 18
    assert estimate_credits(Resolution.R4K, model=NANO_BANANA_PRO_MODEL) == 24
    assert estimate_credits(Resolution.R1K, model="unknown") is None
    for resolution, credits in ((Resolution.R1K, 4), (Resolution.R2K, 6), (Resolution.R4K, 9), (Resolution.R8K, 18)):
        assert estimate_credits(resolution, images=2, model=NANO_BANANA_3_MODEL) == credits * 2


def test_dry_run_adds_banana_2_prices_for_each_resolution_and_variant():
    scene = SceneParser().parse(
        "## Settings\nmodel: nano-banana-2\nvariants: 2\n"
        "# Prompt: One\nresolution: 1K\nText\n"
        "# Prompt: Two\nresolution: 2K\nText\n"
        "# Prompt: Four\nresolution: 4K\nText\n",
        Path("scene.md"),
    )
    report = DryRunReport().render(ScenePlanner().plan(scene, Path("out")))
    assert "Estimated image cost: approx. 76 credits" in report


def test_veo_8_second_prices_and_variants():
    lite = estimate_video_cost(VeoModel.LITE, 8, videos=2)
    fast = estimate_video_cost(VeoModel.FAST.value, 8)

    assert lite is not None
    assert (lite.credits, lite.usd) == (60, 0.30)
    assert fast is not None
    assert (fast.credits, fast.usd) == (60, 0.30)


def test_gemini_price_is_per_second_and_scaled_by_variants():
    estimate = estimate_video_cost(
        GEMINI_OMNI_MODEL, 8, GeminiOmniResolution.P720, videos=3
    )

    assert estimate is not None
    assert (estimate.credits, estimate.usd) == (216, 1.08)


def test_unknown_video_prices_are_not_extrapolated():
    assert estimate_video_cost(VeoModel.QUALITY, 8) is None
    assert estimate_video_cost(VeoModel.FAST, 6) is None
    assert estimate_video_cost(GEMINI_OMNI_MODEL, 8, "1080p") is None
    assert estimate_video_cost("unknown-model", 8) is None


def test_dry_run_shows_video_item_and_total_costs():
    scene = SceneParser().parse(
        "## Settings\n"
        "media_type: video\n"
        f"model: {GEMINI_OMNI_MODEL}\n"
        "duration: 8\n"
        "resolution: 720p\n"
        "variants: 2\n"
        "# Prompt: Rain\nA cinematic rainy street.\n",
        Path("scene.md"),
    )
    plan = ScenePlanner().plan(scene, Path("out"))
    report = DryRunReport().render(plan)

    assert "approx. 144 credits (~$0.72) for 2 video(s)" in report
    assert "Estimated video cost (video rates): approx. 144 credits (~$0.72)." in report
    assert "no credit estimate" not in report


def test_grok_video_cost_by_resolution():
    from genimage.models import GROK_VIDEO_MODEL, GrokVideoResolution
    from genimage.pricing import estimate_video_cost

    cost = estimate_video_cost(GROK_VIDEO_MODEL, 10, GrokVideoResolution.P720, videos=2)
    assert cost.credits == 90.0
    assert round(cost.usd, 4) == 0.45
    assert estimate_video_cost(GROK_VIDEO_MODEL, 5, None).credits == 12.0
    assert estimate_video_cost(GROK_VIDEO_MODEL, 5, "4k") is None
