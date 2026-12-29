"""Data models of a scene (a Markdown file with multiple prompts)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ..models import AspectRatio, GeminiOmniResolution, GrokVideoResolution, MiniMaxResolution, OutputFormat, Resolution


@dataclass(frozen=True)
class SceneSettings:
    """Settings that can be set globally (header) or per prompt.

    ``None`` means "not set" and falls back to the next higher level:
    prompt -> scene -> default value.

    ``variants``: how many media files are generated per prompt. The API has
    no such parameter; each variant is a separate task.
    """

    aspect_ratio: AspectRatio | None = None
    resolution: Resolution | GeminiOmniResolution | GrokVideoResolution | MiniMaxResolution | None = None
    output_format: OutputFormat | None = None
    variants: int | None = None
    media_type: str | None = None
    model: str | None = None
    duration: int | None = None
    first_frame: str | None = None
    last_frame: str | None = None

    def over(self, fallback: "SceneSettings") -> "SceneSettings":
        """Values set on ``self`` win, otherwise ``fallback``."""
        return SceneSettings(
            aspect_ratio=self.aspect_ratio or fallback.aspect_ratio,
            resolution=self.resolution or fallback.resolution,
            output_format=self.output_format or fallback.output_format,
            variants=self.variants or fallback.variants,
            media_type=self.media_type or fallback.media_type,
            model=self.model or fallback.model,
            duration=self.duration or fallback.duration,
            first_frame=self.first_frame or fallback.first_frame,
            last_frame=self.last_frame or fallback.last_frame,
        )


@dataclass(frozen=True)
class ReferenceImage:
    """An entry from ``## References``.

    Attributes:
        alias: Name without ``#``, lowercase (e.g. ``man``).
        path: Local file, resolved relative to the Markdown file.
        description: How the image is referred to in the prompt
            (e.g. ``the red vintage car``). Empty = alias as name.
        line: Line number (for error messages).
    """

    alias: str
    path: Path
    description: str = ""
    line: int = 0

    @property
    def label(self) -> str:
        """Text that replaces ``#alias`` in the prompt."""
        return self.description or self.alias


@dataclass(frozen=True)
class ScenePrompt:
    """A ``# Prompt: <title>`` block.

    Attributes:
        title: Short description from the heading, also used as the file name.
        text: Prompt text without the style prefix.
        settings: Overrides for this prompt only.
        line: Line number of the heading (for error messages).
        active: Disabled prompts are kept but not executed.
    """

    title: str
    text: str
    settings: SceneSettings
    line: int
    active: bool = True


@dataclass(frozen=True)
class Scene:
    """A complete scene.

    Attributes:
        name: From ``# Scene: <name>`` or the file name.
        style: Global style instruction, prepended to every prompt.
        settings: Global settings from ``## Settings``.
        references: Directory from ``## References``; prompts use it via ``#alias``.
        prompts: All prompts in file order.
        source: Path of the Markdown file.
    """

    name: str
    style: str
    settings: SceneSettings
    references: tuple[ReferenceImage, ...]
    prompts: tuple[ScenePrompt, ...]
    source: Path
