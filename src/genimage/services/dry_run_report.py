"""Text output of a ``BatchPlan`` without API calls (dry run)."""

from __future__ import annotations

import json
import math

from ..api.mappers import create_task_request_to_json
from ..pricing import credits_to_usd, estimate_credits, estimate_video_cost
from ..scene import BatchPlan
from .rate_limiter import DEFAULT_MAX_REQUESTS, DEFAULT_WINDOW_SECONDS


class DryRunReport:
    """Shows what a real run would send.

    Reference images appear in the JSON as ``upload://<file>`` because the real
    URL is only created during upload.
    """

    def __init__(self, show_json: bool = False) -> None:
        self._show_json = show_json

    def render(self, plan: BatchPlan) -> str:
        scene = plan.scene
        out = [
            f"Scene:      {scene.name}  ({scene.source})",
            f"Output:     {plan.output_dir}",
            f"Prompts:    {len(scene.prompts)} ({sum(not p.active for p in scene.prompts)} disabled, "
            f"{len(plan.items)} valid, {len(plan.problems)} invalid)",
            f"References: {len(plan.unique_references)} file(s) to upload",
            "Style:" if scene.style else "Style:      (none)",
            *(f"     {line}" for line in scene.style.splitlines()),
            "",
        ]
        for item in plan.items:
            job = item.job
            video_estimate = (
                estimate_video_cost(item.video_model, item.video_duration, item.video_resolution, item.variants, len(item.references))
                if item.media_type == "video"
                else None
            )
            suffix = "mp4" if item.media_type == "video" else job.output_format.value
            files = ", ".join(f"{stem}.{suffix}" for stem in item.output_stems)
            frame_labels = (["first frame"] if item.first_frame else []) + (["last frame"] if item.last_frame else [])
            refs = ", ".join(
                (
                    f"#{r.reference.alias} → {frame_labels[r.position - 1]} ({r.reference.path.name})"
                    if frame_labels
                    else f"#{r.reference.alias} → reference image {r.position} ({r.reference.path.name})"
                )
                for r in item.references
            )
            out += [
                f"── [{item.index:02d}] {item.title}",
                f"   File:       {files}",
                f"   Media:      {item.media_type}",
                f"   Settings:   {job.aspect_ratio.value}, "
                + (
                    f"{item.video_model.value if hasattr(item.video_model, 'value') else item.video_model}, "
                    f"{item.video_duration}s, "
                    + (f"{item.video_resolution.value}, " if item.video_resolution else "")
                    if item.media_type == "video"
                    else f"{job.model}, {job.resolution.value}, {job.output_format.value}, "
                )
                + f"{item.variants} variant(s)",
                *(
                    [
                        "   Cost:       "
                        + (
                            f"approx. {video_estimate.credits:g} credits (~${video_estimate.usd:.2f}) "
                            f"for {item.variants} video(s)"
                            if video_estimate is not None
                            else "no rate on file for this model/resolution/duration combination"
                        )
                    ]
                    if item.media_type == "video"
                    else []
                ),
                f"   References: {refs or '(none)'}",
                "   Prompt:",
                *(f"     {line}" for line in job.prompt.splitlines()),
            ]
            if self._show_json:
                placeholders = tuple(f"upload://{p.name}" for p in job.reference_images)
                request = (
                    item.to_video_request(placeholders)
                    if item.media_type == "video"
                    else job.to_request(placeholders)
                )
                body = create_task_request_to_json(request)
                out += ["   Request:", *(f"     {l}" for l in json.dumps(body, indent=2, ensure_ascii=False).splitlines())]
            out.append("")

        for warning in plan.warnings:
            out.append(f"! Note: {warning}")
        for problem in plan.problems:
            out.append(f"✗ [{problem.index:02d}] {problem.title}: {problem.message}")

        windows = math.ceil(plan.task_count / DEFAULT_MAX_REQUESTS)
        image_items = [i for i in plan.items if i.media_type == "image"]
        image_estimates = [
            estimate_credits(i.job.resolution, i.variants, i.job.model)
            for i in image_items
        ]
        image_credits = sum(estimate for estimate in image_estimates if estimate is not None)
        video_items = [item for item in plan.items if item.media_type == "video"]
        video_estimates = [
            estimate_video_cost(item.video_model, item.video_duration, item.video_resolution, item.variants, len(item.references))
            for item in video_items
        ]
        known_video_estimates = [estimate for estimate in video_estimates if estimate is not None]
        cost_lines: list[str] = []
        if image_credits:
            label = " (known image rates)" if None in image_estimates else ""
            cost_lines.append(
                f"Estimated image cost{label}: approx. {image_credits:g} credits "
                f"(~${credits_to_usd(image_credits):.2f}, ~{credits_to_usd(image_credits) * 100:.1f} cents; "
                "excluding existing images)."
            )
        if None in image_estimates:
            cost_lines.append("No rate on file for other image models.")
        if video_items:
            if known_video_estimates:
                credits = sum(estimate.credits for estimate in known_video_estimates)
                usd = sum(estimate.usd for estimate in known_video_estimates)
                label = "known video rates" if len(known_video_estimates) < len(video_items) else "video rates"
                cost_lines.append(f"Estimated video cost ({label}): approx. {credits:g} credits (~${usd:.2f}).")
            if len(known_video_estimates) < len(video_items):
                cost_lines.append(
                    "No rate on file for other video model/resolution/duration combinations."
                )
        if not image_items and not video_items:
            cost_lines.append("No costs to estimate.")
        out += [
            "",
            f"Dry run: nothing sent. A real run would make {len(plan.unique_references)} upload(s) "
            f"and {plan.task_count} createTask call(s) for {len(plan.items)} prompt(s) "
            f"(rate limit {DEFAULT_MAX_REQUESTS}/{DEFAULT_WINDOW_SECONDS:g}s → approx. {windows} time window(s)).",
            *cost_lines,
        ]
        if not plan.is_valid:
            out.append("Plan is invalid: please fix the marked errors.")
        return "\n".join(out)
