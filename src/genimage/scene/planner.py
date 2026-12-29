"""Builds an executable batch plan from a scene (without API calls)."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from ..models import (
    AspectRatio,
    GEMINI_OMNI_MODEL,
    GeminiOmniInput,
    GeminiOmniResolution,
    GeminiOmniTaskRequest,
    GROK_ASPECT_RATIOS,
    GROK_VIDEO_MODEL,
    GrokVideoInput,
    GrokVideoResolution,
    GrokVideoTaskRequest,
    MAX_MINIMAX_PROMPT_LENGTH,
    MINIMAX_ASPECT_RATIOS,
    MINIMAX_H3_IMAGE_MODEL,
    MINIMAX_H3_MODEL,
    MINIMAX_H3_MODELS,
    MINIMAX_H3_REFERENCE_MODEL,
    MINIMAX_H3_TEXT_MODEL,
    MiniMaxH3Input,
    MiniMaxH3TaskRequest,
    MiniMaxResolution,
    GenerationJob,
    NANO_BANANA_PRO_MODEL,
    OutputFormat,
    Resolution,
    Veo3Input,
    Veo3TaskRequest,
    VeoGenerationType,
    VeoModel,
)
from .models import ReferenceImage, Scene, ScenePrompt, SceneSettings
from .references import ReferenceResolver, ResolvedPrompt, ResolvedReference, remove_alias, used_aliases

ALLOWED_REFERENCE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp")
MAX_REFERENCE_BYTES = 30 * 1024 * 1024
MAX_GEMINI_REFERENCE_BYTES = 20 * 1024 * 1024
MAX_GROK_PROMPT_LENGTH = 4096
MAX_GROK_REFERENCES = 7

DEFAULT_SETTINGS = SceneSettings(
    aspect_ratio=AspectRatio.SQUARE,
    resolution=Resolution.R1K,
    output_format=OutputFormat.PNG,
    variants=1,
)


@dataclass(frozen=True)
class BatchItem:
    """A scene prompt, ready to send.

    Attributes:
        index: 1-based position in the scene.
        title: Title from ``# Prompt: <title>``.
        job: Complete job (resolved prompt incl. style, references, settings).
        references: Which ``#alias`` gets which image number in the request;
            same order as ``job.reference_images``.
        output_stem: File name without extension, e.g. ``03_summit-panorama``.
        variants: Number of images (= tasks) for this prompt.
    """

    index: int
    title: str
    job: GenerationJob
    references: tuple[ResolvedReference, ...]
    output_stem: str
    variants: int = 1
    media_type: str = "image"
    video_model: VeoModel | str | None = None
    video_duration: int | None = None
    video_resolution: GeminiOmniResolution | GrokVideoResolution | MiniMaxResolution | None = None
    first_frame: bool = False
    last_frame: bool = False

    def _frame_urls(self, image_urls: tuple[str, ...]) -> tuple[str | None, str | None]:
        """In frame mode, the start and end frame (if set) appear in ``image_urls`` in this order."""
        first = image_urls[0] if self.first_frame else None
        last = image_urls[-1] if self.last_frame else None
        return first, last

    @property
    def frame_mode(self) -> bool:
        return self.first_frame or self.last_frame

    def to_video_request(
        self, image_urls: tuple[str, ...]
    ) -> Veo3TaskRequest | GeminiOmniTaskRequest | GrokVideoTaskRequest | MiniMaxH3TaskRequest:
        """Builds the model-specific request for the planned video prompt."""
        if self.media_type != "video":
            raise ValueError("BatchItem is not a video item")
        first_url, last_url = self._frame_urls(image_urls)
        if self.video_model == MINIMAX_H3_MODEL:
            resolution = (
                self.video_resolution if isinstance(self.video_resolution, MiniMaxResolution) else MiniMaxResolution.P768
            )
            aspect = self.job.aspect_ratio.value
            common = {"prompt": self.job.prompt, "duration": self.video_duration or 6, "resolution": resolution}
            if self.frame_mode:
                return MiniMaxH3TaskRequest(
                    model=MINIMAX_H3_IMAGE_MODEL,
                    input=MiniMaxH3Input(first_frame_url=first_url, last_frame_url=last_url, **common),
                )
            if image_urls:
                return MiniMaxH3TaskRequest(
                    model=MINIMAX_H3_REFERENCE_MODEL,
                    input=MiniMaxH3Input(
                        reference_image_urls=image_urls,
                        aspect_ratio="adaptive" if aspect == "auto" else aspect,
                        **common,
                    ),
                )
            return MiniMaxH3TaskRequest(
                model=MINIMAX_H3_TEXT_MODEL,
                input=MiniMaxH3Input(aspect_ratio=aspect, **common),
            )
        if self.video_model == GROK_VIDEO_MODEL:
            resolution = self.video_resolution
            return GrokVideoTaskRequest(
                input=GrokVideoInput(
                    prompt=self.job.prompt,
                    image_urls=() if self.frame_mode else image_urls,
                    first_frame_url=first_url,
                    last_frame_url=last_url,
                    aspect_ratio=self.job.aspect_ratio.value,
                    resolution=resolution if isinstance(resolution, GrokVideoResolution) else GrokVideoResolution.P720,
                    duration=self.video_duration or 8,
                )
            )
        if self.video_model == GEMINI_OMNI_MODEL:
            return GeminiOmniTaskRequest(
                input=GeminiOmniInput(
                    prompt=self.job.prompt,
                    image_urls=() if self.frame_mode else image_urls,
                    first_frame_url=first_url,
                    last_frame_url=last_url,
                    aspect_ratio=self.job.aspect_ratio.value,
                    duration=self.video_duration,
                    resolution=self.video_resolution or GeminiOmniResolution.P720,
                )
            )
        if self.frame_mode:
            generation_type = VeoGenerationType.FIRST_AND_LAST_FRAMES_2_VIDEO
        else:
            generation_type = (
                VeoGenerationType.REFERENCE_2_VIDEO
                if image_urls
                else VeoGenerationType.TEXT_2_VIDEO
            )
        veo_model = self.video_model if isinstance(self.video_model, VeoModel) else VeoModel.FAST
        return Veo3TaskRequest(
            input=Veo3Input(
                prompt=self.job.prompt,
                image_urls=image_urls,
                model=veo_model,
                aspect_ratio=self.job.aspect_ratio.value,
                duration=self.video_duration,
                generation_type=generation_type,
            )
        )

    @property
    def output_stems(self) -> tuple[str, ...]:
        """One file name per variant: ``03_x`` or ``03_x_v1``, ``03_x_v2``, ..."""
        if self.variants == 1:
            return (self.output_stem,)
        return tuple(f"{self.output_stem}_v{n}" for n in range(1, self.variants + 1))


@dataclass(frozen=True)
class BatchProblem:
    """An error found before sending."""

    index: int
    title: str
    message: str


@dataclass(frozen=True)
class BatchPlan:
    """Everything a run would do. Used for both dry runs and real runs.

    Attributes:
        scene: The parsed scene.
        output_dir: Target folder for the images.
        items: Valid prompts.
        problems: Invalid prompts; if the list is not empty, no run is started.
        warnings: Notes that don't block the run (e.g. an unused reference).
    """

    scene: Scene
    output_dir: Path
    items: tuple[BatchItem, ...]
    problems: tuple[BatchProblem, ...]
    warnings: tuple[str, ...] = ()

    @property
    def is_valid(self) -> bool:
        return not self.problems

    @property
    def task_count(self) -> int:
        return sum(item.variants for item in self.items)

    @property
    def unique_references(self) -> tuple[Path, ...]:
        seen: dict[Path, None] = {}
        for item in self.items:
            for path in item.job.reference_images:
                seen.setdefault(path.resolve(), None)
        return tuple(seen)


class ScenePlanner:
    """Combines style + prompt, resolves ``#alias`` and settings, checks reference images."""

    def plan(self, scene: Scene, output_root: Path) -> BatchPlan:
        resolver = ReferenceResolver(scene.references)
        items: list[BatchItem] = []
        problems: list[BatchProblem] = []
        for index, prompt in enumerate(scene.prompts, start=1):
            if not prompt.active:
                continue
            try:
                items.append(self._build_item(scene, prompt, index, resolver))
            except ValueError as error:
                problems.append(BatchProblem(index, prompt.title, str(error)))
        if not any(prompt.active for prompt in scene.prompts):
            problems.append(BatchProblem(0, "Scene", "No active prompt found"))
        return BatchPlan(
            scene=scene,
            output_dir=output_root / slugify(scene.name),
            items=tuple(items),
            problems=tuple(problems),
            warnings=_unused_reference_warnings(scene),
        )

    def _build_item(
        self, scene: Scene, prompt: ScenePrompt, index: int, resolver: ReferenceResolver
    ) -> BatchItem:
        settings = prompt.settings.over(scene.settings).over(DEFAULT_SETTINGS)
        media_type = settings.media_type or "image"
        video_model: VeoModel | str | None = None
        video_duration: int | None = None
        video_resolution: GeminiOmniResolution | GrokVideoResolution | MiniMaxResolution | None = None
        minimax_forced: str | None = None
        aspect_ratio = settings.aspect_ratio
        if media_type == "video":
            selected_model = (settings.model or VeoModel.FAST.value).strip().lower()
            if selected_model in (MINIMAX_H3_MODEL, *MINIMAX_H3_MODELS):
                video_model = MINIMAX_H3_MODEL
                minimax_forced = selected_model if selected_model != MINIMAX_H3_MODEL else None
                if prompt.settings.resolution is None and scene.settings.resolution is None:
                    video_resolution = MiniMaxResolution.P768
                elif isinstance(settings.resolution, MiniMaxResolution):
                    video_resolution = settings.resolution
                elif settings.resolution is Resolution.R2K:
                    video_resolution = MiniMaxResolution.K2
                else:
                    raise ValueError("MiniMax H3 resolution must be 768P or 2K")
                video_duration = settings.duration or 6
                if not 4 <= video_duration <= 15:
                    raise ValueError("MiniMax H3 duration must be between 4 and 15 seconds")
            elif selected_model in (GROK_VIDEO_MODEL, "grok-imagine/video-1.5-preview", "grok-video-1.5"):
                video_model = GROK_VIDEO_MODEL
                if aspect_ratio == DEFAULT_SETTINGS.aspect_ratio and not (
                    prompt.settings.aspect_ratio or scene.settings.aspect_ratio
                ):
                    aspect_ratio = AspectRatio.AUTO
                if aspect_ratio.value not in GROK_ASPECT_RATIOS:
                    raise ValueError(f"Grok Video 1.5 only supports aspect_ratio {', '.join(GROK_ASPECT_RATIOS)}")
                requested = settings.resolution
                if prompt.settings.resolution is None and scene.settings.resolution is None:
                    video_resolution = GrokVideoResolution.P720
                else:
                    try:
                        video_resolution = GrokVideoResolution(
                            requested.value.lower() if requested is not None else ""
                        )
                    except ValueError:
                        raise ValueError("Grok Video 1.5 resolution must be 480p, 720p or 1080p") from None
                video_duration = settings.duration or 8
            elif selected_model in (GEMINI_OMNI_MODEL, "gemini-omni-flash-1-2"):
                video_model = GEMINI_OMNI_MODEL
                if aspect_ratio == DEFAULT_SETTINGS.aspect_ratio and not (
                    prompt.settings.aspect_ratio or scene.settings.aspect_ratio
                ):
                    aspect_ratio = AspectRatio.LANDSCAPE_16_9
                if aspect_ratio.value not in ("16:9", "9:16", "auto"):
                    raise ValueError("Gemini Omni only supports aspect_ratio 16:9, 9:16 or auto")
                if isinstance(settings.resolution, GeminiOmniResolution):
                    video_resolution = settings.resolution
                elif (
                    settings.resolution is Resolution.R4K
                    and (prompt.settings.resolution is not None or scene.settings.resolution is not None)
                ):
                    video_resolution = GeminiOmniResolution.K4
                elif prompt.settings.resolution is not None or scene.settings.resolution is not None:
                    raise ValueError("Gemini Omni resolution must be 360p, 720p, 1080p or 4k")
                else:
                    video_resolution = GeminiOmniResolution.P720
                video_duration = settings.duration or (8 if scene.references else 6)
            else:
                try:
                    video_model = VeoModel(selected_model)
                except ValueError:
                    allowed = ", ".join(model.value for model in VeoModel)
                    allowed += f", {GEMINI_OMNI_MODEL}, {GROK_VIDEO_MODEL}, {MINIMAX_H3_MODEL}"
                    raise ValueError(f"invalid video model '{settings.model}'; allowed: {allowed}") from None
                if aspect_ratio.value not in ("16:9", "9:16"):
                    raise ValueError("Veo only supports aspect_ratio 16:9 or 9:16")
                if settings.duration is not None and settings.duration not in (4, 6, 8):
                    raise ValueError("Veo duration must be 4, 6 or 8 seconds")
                if isinstance(settings.resolution, (GeminiOmniResolution, GrokVideoResolution, MiniMaxResolution)):
                    raise ValueError("Veo does not use video resolutions (360p/480p/720p/768P/1080p/4k)")
                video_duration = settings.duration or (8 if scene.references else 6)
        composed = compose_prompt(scene.style, prompt.text)
        first_frame: ReferenceImage | None = None
        last_frame: ReferenceImage | None = None
        if settings.first_frame or settings.last_frame:
            if media_type != "video":
                name = "first_frame" if settings.first_frame else "last_frame"
                raise ValueError(f"{name} is only allowed with media_type: video")
            if settings.first_frame:
                first_frame = resolver.get(settings.first_frame)
            if settings.last_frame:
                last_frame = resolver.get(settings.last_frame)
                if first_frame is None and video_model != MINIMAX_H3_MODEL:
                    raise ValueError("last_frame requires a first_frame (only MiniMax H3 allows an end frame on its own)")
                if video_model == GEMINI_OMNI_MODEL and not 3 <= (video_duration or 0) <= 10:
                    raise ValueError("Gemini Omni with start and end frames only supports 3 to 10 seconds")
            frames = tuple(frame for frame in (first_frame, last_frame) if frame is not None)
            for frame in frames:
                composed = remove_alias(composed, frame.alias)
            resolved = resolver.resolve(composed, numbered=False)
            # Frame mode only allows start/end frames; other #aliases remain plain text.
            resolved = ResolvedPrompt(
                text=resolved.text.strip(),
                references=tuple(ResolvedReference(n, frame) for n, frame in enumerate(frames, start=1)),
            )
        else:
            resolved = resolver.resolve(composed)
        frame_mode = first_frame is not None or last_frame is not None
        for path in resolved.paths:
            _check_reference(path)
        if media_type == "video" and video_model == MINIMAX_H3_MODEL:
            explicit_aspect = bool(prompt.settings.aspect_ratio or scene.settings.aspect_ratio)
            mode = (
                MINIMAX_H3_IMAGE_MODEL if frame_mode
                else MINIMAX_H3_REFERENCE_MODEL if resolved.paths
                else MINIMAX_H3_TEXT_MODEL
            )
            if minimax_forced and minimax_forced != mode:
                raise ValueError(f"model {minimax_forced} does not match the references of this prompt ({mode})")
            if mode == MINIMAX_H3_IMAGE_MODEL:
                if explicit_aspect:
                    raise ValueError("MiniMax H3 image-to-video does not accept aspect_ratio")
                aspect_ratio = AspectRatio.AUTO
            elif mode == MINIMAX_H3_REFERENCE_MODEL:
                aspect_ratio = aspect_ratio if explicit_aspect else AspectRatio.AUTO
                if len(resolved.paths) > 9:
                    raise ValueError("MiniMax H3 supports at most 9 reference images")
            else:
                aspect_ratio = aspect_ratio if explicit_aspect else AspectRatio.LANDSCAPE_16_9
            if aspect_ratio is not AspectRatio.AUTO and aspect_ratio.value not in MINIMAX_ASPECT_RATIOS:
                raise ValueError(f"MiniMax H3 only supports aspect_ratio {', '.join(MINIMAX_ASPECT_RATIOS)}")
            if aspect_ratio is AspectRatio.AUTO and mode == MINIMAX_H3_TEXT_MODEL:
                raise ValueError("MiniMax H3 text-to-video requires a specific aspect_ratio")
            if len(resolved.text) > MAX_MINIMAX_PROMPT_LENGTH:
                raise ValueError(f"MiniMax H3 prompt must not exceed {MAX_MINIMAX_PROMPT_LENGTH} characters")
            oversized = [path for path in resolved.paths if path.stat().st_size > MAX_REFERENCE_BYTES]
            if oversized:
                raise ValueError(f"MiniMax reference images must not exceed 30 MB: {oversized[0]}")
        is_veo = media_type == "video" and isinstance(video_model, VeoModel)
        if is_veo and not frame_mode and len(resolved.paths) > 3:
            raise ValueError("Veo supports at most 3 used reference images")
        if is_veo and not frame_mode and resolved.paths and video_duration != 8:
            raise ValueError("REFERENCE_2_VIDEO only supports 8 seconds")
        if media_type == "video" and video_model == GROK_VIDEO_MODEL:
            if not 1 <= len(resolved.paths) <= MAX_GROK_REFERENCES:
                raise ValueError(f"Grok Video 1.5 requires 1 to {MAX_GROK_REFERENCES} reference images")
            if not 1 <= (video_duration or 0) <= 15:
                raise ValueError("Grok Video 1.5 duration must be between 1 and 15 seconds")
            if len(resolved.text) > MAX_GROK_PROMPT_LENGTH:
                raise ValueError(f"Grok Video 1.5 prompt must not exceed {MAX_GROK_PROMPT_LENGTH} characters")
            oversized = [path for path in resolved.paths if path.stat().st_size > MAX_GEMINI_REFERENCE_BYTES]
            if oversized:
                raise ValueError(f"Grok reference images must not exceed 20 MB: {oversized[0]}")
        if media_type == "video" and video_model == GEMINI_OMNI_MODEL and len(resolved.paths) > 6:
            raise ValueError("Gemini Omni supports at most 6 used reference images")
        if media_type == "video" and video_model == GEMINI_OMNI_MODEL:
            oversized = [path for path in resolved.paths if path.stat().st_size > MAX_GEMINI_REFERENCE_BYTES]
            if oversized:
                raise ValueError(f"Gemini reference images must not exceed 20 MB: {oversized[0]}")
        if media_type == "image" and isinstance(settings.resolution, (GeminiOmniResolution, GrokVideoResolution, MiniMaxResolution)):
            raise ValueError("360p/480p/720p/768P/1080p/4k resolutions are only valid for video")
        if media_type == "image" and settings.duration not in (None, 4, 6, 8):
            raise ValueError("duration other than 4/6/8 seconds is only valid for video")
        job = GenerationJob(
            prompt=resolved.text,
            reference_images=resolved.paths,
            aspect_ratio=aspect_ratio,  # type: ignore[arg-type]
            resolution=settings.resolution if isinstance(settings.resolution, Resolution) else DEFAULT_SETTINGS.resolution,  # type: ignore[arg-type]
            output_format=settings.output_format,  # type: ignore[arg-type]
            model=(settings.model or NANO_BANANA_PRO_MODEL).strip().lower() if media_type == "image" else NANO_BANANA_PRO_MODEL,
        )
        return BatchItem(
            index=index,
            title=prompt.title,
            job=job,
            references=resolved.references,
            output_stem=f"{index:02d}_{slugify(prompt.title)}",
            variants=settings.variants,  # type: ignore[arg-type]
            media_type=media_type,
            video_model=video_model,
            video_duration=video_duration,
            video_resolution=video_resolution,
            first_frame=first_frame is not None,
            last_frame=last_frame is not None,
        )


def compose_prompt(style: str, text: str) -> str:
    """Prepends the global style instruction to the prompt."""
    return f"{style}\n\n{text}" if style else text


def slugify(value: str) -> str:
    ascii_value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", ascii_value).strip("-").lower()
    return slug[:60] or "prompt"


def _unused_reference_warnings(scene: Scene) -> tuple[str, ...]:
    used = used_aliases(scene.style)
    for settings in (scene.settings, *(p.settings for p in scene.prompts if p.active)):
        used.update(alias for alias in (settings.first_frame, settings.last_frame) if alias)
    for prompt in scene.prompts:
        if prompt.active:
            used |= used_aliases(prompt.text)
    return tuple(
        f"Reference #{r.alias} ({r.path.name}) is not used in any prompt"
        for r in scene.references
        if r.alias not in used
    )


def _check_reference(path: Path) -> None:
    if not path.is_file():
        raise ValueError(f"Reference image not found: {path}")
    if path.suffix.lower() not in ALLOWED_REFERENCE_SUFFIXES:
        raise ValueError(f"Reference image must be JPEG, PNG or WebP: {path}")
    if path.stat().st_size > MAX_REFERENCE_BYTES:
        raise ValueError(f"Reference image larger than 30 MB: {path}")
