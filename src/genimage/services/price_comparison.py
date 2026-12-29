"""Price comparison of a scene across all models with a rate on file."""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

from ..errors import KieError
from ..models import (
    GEMINI_OMNI_MODEL,
    GROK_VIDEO_MODEL,
    MINIMAX_H3_MODEL,
    NANO_BANANA_2_MODEL,
    NANO_BANANA_3_MODEL,
    NANO_BANANA_PRO_MODEL,
    GeminiOmniResolution,
    GrokVideoResolution,
    MiniMaxResolution,
    Resolution,
    VeoModel,
)
from ..pricing import credits_to_usd, estimate_credits, estimate_video_cost
from ..scene import Scene, ScenePlanner

_VIDEO_CANDIDATES: tuple[tuple[str, object | None], ...] = (
    (VeoModel.LITE.value, None),
    (VeoModel.FAST.value, None),
    (GEMINI_OMNI_MODEL, GeminiOmniResolution.P720),
    (GROK_VIDEO_MODEL, GrokVideoResolution.P480),
    (GROK_VIDEO_MODEL, GrokVideoResolution.P720),
    (GROK_VIDEO_MODEL, GrokVideoResolution.P1080),
    (MINIMAX_H3_MODEL, MiniMaxResolution.P768),
    (MINIMAX_H3_MODEL, MiniMaxResolution.K2),
)
_IMAGE_CANDIDATES: tuple[tuple[str, Resolution], ...] = (
    (NANO_BANANA_PRO_MODEL, Resolution.R1K),
    (NANO_BANANA_PRO_MODEL, Resolution.R2K),
    (NANO_BANANA_PRO_MODEL, Resolution.R4K),
    (NANO_BANANA_2_MODEL, Resolution.R1K),
    (NANO_BANANA_2_MODEL, Resolution.R2K),
    (NANO_BANANA_2_MODEL, Resolution.R4K),
    (NANO_BANANA_3_MODEL, Resolution.R1K),
    (NANO_BANANA_3_MODEL, Resolution.R2K),
    (NANO_BANANA_3_MODEL, Resolution.R4K),
    (NANO_BANANA_3_MODEL, Resolution.R8K),
)


@dataclass(frozen=True)
class PriceRow:
    """Estimated cost of the whole scene for one model/resolution."""

    model: str
    resolution: str
    credits: float | None
    usd: float | None
    note: str = ""


class PriceComparison:
    """Plans the scene with each candidate and sums up the estimated costs."""

    def compare(self, scene: Scene, output_root: Path) -> tuple[str, tuple[PriceRow, ...]]:
        media_types = {p.settings.over(scene.settings).media_type or "image" for p in scene.prompts}
        if len(media_types) != 1:
            raise KieError("Price comparison not possible: scene mixes image and video prompts")
        media_type = media_types.pop()
        candidates = _IMAGE_CANDIDATES if media_type == "image" else _VIDEO_CANDIDATES
        rows = [self._row(scene, output_root, media_type, model, resolution) for model, resolution in candidates]
        priced = sorted((r for r in rows if r.credits is not None), key=lambda r: r.credits or 0.0)
        unpriced = [r for r in rows if r.credits is None]
        return media_type, tuple(priced + unpriced)

    def _row(self, scene: Scene, output_root: Path, media_type: str, model: str, resolution: object | None) -> PriceRow:
        label = getattr(resolution, "value", "") or "–"
        variant = replace(
            scene,
            settings=replace(scene.settings, model=model, resolution=resolution, media_type=media_type),
            prompts=tuple(
                replace(p, settings=replace(p.settings, model=None, resolution=None, media_type=None))
                for p in scene.prompts
            ),
        )
        plan = ScenePlanner().plan(variant, output_root)
        if not plan.is_valid:
            problem = plan.problems[0]
            more = f" (+{len(plan.problems) - 1} more)" if len(plan.problems) > 1 else ""
            return PriceRow(model, label, None, None, f"not possible: [{problem.index:02d}] {problem.message}{more}")

        credits = 0.0
        for item in plan.items:
            if media_type == "image":
                estimate = estimate_credits(item.job.resolution, item.variants, item.job.model)
                cost = estimate
            else:
                video = estimate_video_cost(
                    item.video_model, item.video_duration, item.video_resolution, item.variants, len(item.references)
                )
                cost = video.credits if video else None
            if cost is None:
                return PriceRow(
                    model, label, None, None,
                    f"no rate for prompt [{item.index:02d}] (e.g. duration {item.video_duration}s)"
                    if media_type == "video"
                    else f"no rate for prompt [{item.index:02d}]",
                )
            credits += cost
        return PriceRow(model, label, credits, credits_to_usd(credits))

    def render(self, scene: Scene, output_root: Path) -> str:
        media_type, rows = self.compare(scene, output_root)
        tasks = sum(
            (p.settings.variants or scene.settings.variants or 1) for p in scene.prompts
        )
        out = [
            f"Price comparison: {scene.name}  ({scene.source})",
            f"Medium: {media_type}, {len(scene.prompts)} prompt(s), {tasks} task(s) incl. variants",
            "Settings such as model/resolution are overridden per candidate; "
            "aspect ratio, duration and references stay as in the scene.",
            "",
            f"{'Model':<34}{'Resolution':<11}{'Credits':>9}{'USD':>9}  Note",
        ]
        for row in rows:
            credits = f"{row.credits:g}" if row.credits is not None else "–"
            usd = f"{row.usd:.2f}" if row.usd is not None else "–"
            out.append(f"{row.model:<34}{row.resolution:<11}{credits:>9}{usd:>9}  {row.note}")
        out += [
            "",
            "Estimate without top-up bonus and excluding existing files; "
            "the API reports actual consumption.",
        ]
        return "\n".join(out)


