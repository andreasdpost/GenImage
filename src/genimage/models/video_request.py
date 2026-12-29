"""Request models for video models on the shared market task endpoint."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

MAX_VIDEO_PROMPT_LENGTH = 20_000
MAX_VIDEO_REFERENCE_IMAGES = 3
MAX_GEMINI_REFERENCE_IMAGES = 6


class GeminiOmniResolution(str, Enum):
    """Resolution of the Gemini Omni video result."""

    P360 = "360p"
    P720 = "720p"
    P1080 = "1080p"
    K4 = "4k"


GEMINI_OMNI_MODEL = "google/gemini-omni-flash-1-2"
GROK_VIDEO_MODEL = "grok-imagine-video-1-5-preview"
MINIMAX_H3_MODEL = "minimax-h3"
MINIMAX_H3_TEXT_MODEL = "minimax-h3/text-to-video"
MINIMAX_H3_IMAGE_MODEL = "minimax-h3/image-to-video"
MINIMAX_H3_REFERENCE_MODEL = "minimax-h3/reference-to-video"
MINIMAX_H3_MODELS = (MINIMAX_H3_TEXT_MODEL, MINIMAX_H3_IMAGE_MODEL, MINIMAX_H3_REFERENCE_MODEL)
MAX_MINIMAX_PROMPT_LENGTH = 7000
MINIMAX_ASPECT_RATIOS = ("21:9", "16:9", "4:3", "1:1", "3:4", "9:16")


class MiniMaxResolution(str, Enum):
    """Resolution of the MiniMax H3 video."""

    P768 = "768P"
    K2 = "2K"
MAX_GROK_PROMPT_LENGTH = 4096
MAX_GROK_IMAGES = 7
GROK_ASPECT_RATIOS = ("1:1", "16:9", "9:16", "4:3", "3:4", "3:2", "2:3", "auto")


class GrokVideoResolution(str, Enum):
    """Resolution of the Grok Imagine Video 1.5 result."""

    P480 = "480p"
    P720 = "720p"
    P1080 = "1080p"


class VeoModel(str, Enum):
    """Veo tier in the ``input.model`` field."""

    FAST = "veo3_fast"
    LITE = "veo3_lite"
    QUALITY = "veo3"


class VeoGenerationType(str, Enum):
    """Generation types supported by Veo."""

    TEXT_2_VIDEO = "TEXT_2_VIDEO"
    FIRST_AND_LAST_FRAMES_2_VIDEO = "FIRST_AND_LAST_FRAMES_2_VIDEO"
    REFERENCE_2_VIDEO = "REFERENCE_2_VIDEO"


@dataclass(frozen=True)
class Veo3Input:
    """The model-specific ``input`` block for KIE Veo 3.1."""

    prompt: str
    image_urls: tuple[str, ...] = ()
    model: VeoModel = VeoModel.FAST
    aspect_ratio: str = "16:9"
    duration: int | None = None
    generation_type: VeoGenerationType | None = None
    watermark: str | None = None
    enable_translation: bool | None = None

    def __post_init__(self) -> None:
        if not self.prompt.strip():
            raise ValueError("prompt must not be empty")
        if len(self.prompt) > MAX_VIDEO_PROMPT_LENGTH:
            raise ValueError(f"prompt is longer than {MAX_VIDEO_PROMPT_LENGTH} characters")
        if len(self.image_urls) > MAX_VIDEO_REFERENCE_IMAGES:
            raise ValueError(f"at most {MAX_VIDEO_REFERENCE_IMAGES} reference images allowed")
        if self.duration is not None and self.duration not in (4, 6, 8):
            raise ValueError("duration must be 4, 6 or 8 seconds")
        if self.generation_type is VeoGenerationType.REFERENCE_2_VIDEO and not 1 <= len(self.image_urls) <= 3:
            raise ValueError("REFERENCE_2_VIDEO requires 1 to 3 image_urls")
        if self.generation_type is VeoGenerationType.FIRST_AND_LAST_FRAMES_2_VIDEO and not 1 <= len(self.image_urls) <= 2:
            raise ValueError("FIRST_AND_LAST_FRAMES_2_VIDEO requires 1 or 2 image_urls")
        if self.generation_type is VeoGenerationType.REFERENCE_2_VIDEO and self.duration not in (None, 8):
            raise ValueError("REFERENCE_2_VIDEO only supports 8 seconds")


@dataclass(frozen=True)
class Veo3TaskRequest:
    """Complete ``createTask`` request for Veo 3.1."""

    input: Veo3Input
    callback_url: str | None = None
    model: str = "veo-3-1"


@dataclass(frozen=True)
class GeminiOmniInput:
    """Input for Gemini Omni: text/references, frames or video edit mode."""

    prompt: str
    duration: int | None = None
    aspect_ratio: str = "16:9"
    resolution: GeminiOmniResolution = GeminiOmniResolution.P720
    seeds: int | None = None
    image_urls: tuple[str, ...] = ()
    character_ids: tuple[str, ...] = ()
    first_frame_url: str | None = None
    last_frame_url: str | None = None
    video_list: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.prompt.strip():
            raise ValueError("prompt must not be empty")
        if len(self.prompt) > MAX_VIDEO_PROMPT_LENGTH:
            raise ValueError(f"prompt is longer than {MAX_VIDEO_PROMPT_LENGTH} characters")
        if self.aspect_ratio not in ("16:9", "9:16", "auto"):
            raise ValueError("aspect_ratio must be 16:9, 9:16 or auto")
        if len(self.image_urls) > MAX_GEMINI_REFERENCE_IMAGES:
            raise ValueError("Gemini Omni allows at most 6 reference images")
        if len(self.character_ids) > 2:
            raise ValueError("Gemini Omni allows at most 2 character_ids")
        if len(self.video_list) > 1:
            raise ValueError("Gemini Omni allows at most one input video")
        if len(self.image_urls) + (2 if self.video_list else 0) > 7:
            raise ValueError("Gemini Omni media quota exceeded: images + 2 per video must not exceed 7")
        if self.seeds is not None and not 10_000 <= self.seeds <= 99_999:
            raise ValueError("seeds must be between 10000 and 99999")

        has_frames = self.first_frame_url is not None or self.last_frame_url is not None
        if self.last_frame_url is not None and self.first_frame_url is None:
            raise ValueError("last_frame_url must not be given without first_frame_url")
        if has_frames and (self.image_urls or self.video_list or self.character_ids):
            raise ValueError("frame mode cannot be combined with image_urls, video_list or character_ids")
        if self.video_list:
            if self.duration is not None:
                raise ValueError("duration must not be set in video edit mode")
        else:
            if self.duration is None:
                raise ValueError("duration is required for this Gemini Omni mode")
            maximum = 10 if self.first_frame_url and self.last_frame_url else 15
            if not 3 <= self.duration <= maximum:
                raise ValueError(f"duration must be between 3 and {maximum} seconds")


@dataclass(frozen=True)
class MiniMaxH3Input:
    """Input for MiniMax H3 (text-, image- or reference-to-video, always with audio)."""

    prompt: str
    duration: int = 6
    resolution: MiniMaxResolution = MiniMaxResolution.K2
    aspect_ratio: str | None = None
    first_frame_url: str | None = None
    last_frame_url: str | None = None
    reference_image_urls: tuple[str, ...] = ()
    reference_video_urls: tuple[str, ...] = ()
    reference_audio_urls: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.prompt.strip():
            raise ValueError("prompt must not be empty")
        if len(self.prompt) > MAX_MINIMAX_PROMPT_LENGTH:
            raise ValueError(f"prompt is longer than {MAX_MINIMAX_PROMPT_LENGTH} characters")
        if not 4 <= self.duration <= 15:
            raise ValueError("duration must be between 4 and 15 seconds")
        if len(self.reference_image_urls) > 9:
            raise ValueError("at most 9 reference_image_urls allowed")
        if len(self.reference_video_urls) > 3:
            raise ValueError("at most 3 reference_video_urls allowed")
        if len(self.reference_audio_urls) > 3:
            raise ValueError("at most 3 reference_audio_urls allowed")
        if self.reference_audio_urls and not (self.reference_image_urls or self.reference_video_urls):
            raise ValueError("reference_audio_urls require reference images or videos")


@dataclass(frozen=True)
class MiniMaxH3TaskRequest:
    """``createTask`` request for one of the three MiniMax H3 video endpoints."""

    input: MiniMaxH3Input
    model: str = MINIMAX_H3_TEXT_MODEL
    callback_url: str | None = None

    def __post_init__(self) -> None:
        if self.model not in MINIMAX_H3_MODELS:
            raise ValueError(f"model must be one of {', '.join(MINIMAX_H3_MODELS)}")
        video = self.input
        has_frames = video.first_frame_url is not None or video.last_frame_url is not None
        has_refs = bool(video.reference_image_urls or video.reference_video_urls)
        if self.model == MINIMAX_H3_TEXT_MODEL:
            if video.aspect_ratio not in MINIMAX_ASPECT_RATIOS:
                raise ValueError(f"aspect_ratio is required: {', '.join(MINIMAX_ASPECT_RATIOS)}")
            if has_frames or has_refs:
                raise ValueError("text-to-video does not accept images or videos")
        elif self.model == MINIMAX_H3_IMAGE_MODEL:
            if not has_frames:
                raise ValueError("first_frame_url or last_frame_url is required")
            if has_refs or video.reference_audio_urls or video.aspect_ratio is not None:
                raise ValueError("image-to-video only accepts frames, no references or aspect_ratio")
        else:
            if not has_refs:
                raise ValueError("reference_image_urls or reference_video_urls is required")
            if has_frames:
                raise ValueError("reference-to-video does not accept frames")
            if video.aspect_ratio not in (None, "adaptive", *MINIMAX_ASPECT_RATIOS):
                raise ValueError(f"aspect_ratio must be adaptive or {', '.join(MINIMAX_ASPECT_RATIOS)}")


@dataclass(frozen=True)
class GrokKeyframe:
    """Intermediate frame at ``timestamp_s`` seconds."""

    url: str
    timestamp_s: int


@dataclass(frozen=True)
class GrokVideoInput:
    """Input for Grok Imagine Video 1.5 Preview (image-to-video with native audio)."""

    prompt: str = ""
    image_urls: tuple[str, ...] = ()
    aspect_ratio: str = "auto"
    resolution: GrokVideoResolution = GrokVideoResolution.P480
    duration: int = 8
    first_frame_url: str | None = None
    last_frame_url: str | None = None
    loop_url: str | None = None
    keyframes: tuple[GrokKeyframe, ...] = ()
    enable_audio: bool | None = None

    def __post_init__(self) -> None:
        if len(self.prompt) > MAX_GROK_PROMPT_LENGTH:
            raise ValueError(f"prompt is longer than {MAX_GROK_PROMPT_LENGTH} characters")
        if self.aspect_ratio not in GROK_ASPECT_RATIOS:
            raise ValueError(f"aspect_ratio must be one of {', '.join(GROK_ASPECT_RATIOS)}")
        if len(self.image_urls) > MAX_GROK_IMAGES:
            raise ValueError(f"Grok Video 1.5 allows at most {MAX_GROK_IMAGES} images in image_urls")
        if not 1 <= self.duration <= 15:
            raise ValueError("duration must be between 1 and 15 seconds")
        if not (self.image_urls or self.first_frame_url or self.loop_url):
            raise ValueError("Grok Video 1.5 requires an image (image_urls, first_frame_url or loop_url)")
        if self.last_frame_url is not None and self.first_frame_url is None:
            raise ValueError("last_frame_url must not be given without first_frame_url")
        if self.loop_url is not None and (
            self.first_frame_url not in (None, self.loop_url) or self.last_frame_url not in (None, self.loop_url)
        ):
            raise ValueError("loop_url cannot be combined with a different first_frame_url/last_frame_url")
        if len(self.keyframes) > 4:
            raise ValueError("at most 4 keyframes allowed")
        stamps = sorted(frame.timestamp_s for frame in self.keyframes)
        if any(not 0 < stamp < self.duration for stamp in stamps):
            raise ValueError("keyframe timestamp_s must be greater than 0 and less than duration")
        if any(b - a < 1 for a, b in zip(stamps, stamps[1:])):
            raise ValueError("keyframes must be at least 1 second apart")


@dataclass(frozen=True)
class GrokVideoTaskRequest:
    """Complete ``createTask`` request for Grok Imagine Video 1.5 Preview."""

    input: GrokVideoInput
    callback_url: str | None = None
    model: str = GROK_VIDEO_MODEL


@dataclass(frozen=True)
class GeminiOmniTaskRequest:
    """Complete ``createTask`` request for Gemini Omni 1.2 Flash."""

    input: GeminiOmniInput
    callback_url: str | None = None
    model: str = GEMINI_OMNI_MODEL

