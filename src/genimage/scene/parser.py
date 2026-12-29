"""Reads a scene Markdown file (format: see docs/scene-format.md)."""

from __future__ import annotations

import re
from pathlib import Path

from ..errors import KieError
from ..models import AspectRatio, GeminiOmniResolution, GrokVideoResolution, MiniMaxResolution, OutputFormat, Resolution
from .models import ReferenceImage, Scene, ScenePrompt, SceneSettings
from .references import ALIAS_PATTERN

_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
_SCENE_HEADING = re.compile(r"^#\s*Scene\s*:\s*(.*?)\s*$", re.IGNORECASE)
_PROMPT_HEADING = re.compile(r"^#\s*Prompt\s*:\s*(.*?)\s*$", re.IGNORECASE)
DISABLED_MARKER = "<!-- genimage:disabled -->"
_SECTION_HEADING = re.compile(r"^##\s*(.+?)\s*$")
_SETTING_LINE = re.compile(
    r"^\s*(?:[-*]\s*)?(aspect[_ ]?ratio|resolution|output[_ ]?format|variants|media[_ ]?type|model|duration|first[_ ]?frame|last[_ ]?frame)\s*:\s*(.*?)\s*$",
    re.IGNORECASE,
)
# - #man: images/man.jpg | the man (mid-40s, grey beard)
_REFERENCE_LINE = re.compile(
    rf"^\s*(?:[-*]\s*)?#({ALIAS_PATTERN})\s*:\s*([^|]+?)\s*(?:\|\s*(.*?))?\s*$"
)


# Guards against typos like "variants: 20" (= 20 paid tasks per prompt).
MAX_VARIANTS = 8


class SceneFormatError(KieError):
    """The Markdown file does not match the scene format."""


class SceneParser:
    """Converts Markdown text into a ``Scene`` object.

    Header (everything before the first ``# Prompt:``):
        ``# Scene: <name>``, ``## Style`` (free text), ``## Settings`` (``key: value``),
        ``## References`` (``#alias: file | description``).
    Prompt blocks:
        ``# Prompt: <title>``, followed by the prompt text; ``key: value`` lines for
        known settings override the global settings.
    """

    def parse_file(self, path: Path) -> Scene:
        return self.parse(path.read_text(encoding="utf-8"), path)

    def parse(self, markdown: str, source: Path) -> Scene:
        # Replace comments with the same number of line breaks so that
        # line numbers in error messages stay correct.
        text = _COMMENT.sub(lambda m: "\n" * m.group(0).count("\n"), markdown)
        lines = text.splitlines()
        original_lines = markdown.splitlines()

        prompt_starts = [i for i, line in enumerate(lines) if _PROMPT_HEADING.match(line)]
        if not prompt_starts:
            raise SceneFormatError(f"{source}: no '# Prompt: ...' heading found")

        sections = self._split_header(lines[: prompt_starts[0]])
        bounds = prompt_starts + [len(lines)]
        return Scene(
            name=sections.name or source.stem,
            style=_join_paragraph([line for _, line in sections.get("style")]),
            settings=self._parse_settings(sections.get("settings"), source, strict=True)[0],
            references=self._parse_references(sections.get("references"), source),
            prompts=tuple(
                self._parse_prompt(
                    lines, start, end, source,
                    active=not (
                        start + 1 < end
                        and original_lines[start + 1].strip() == DISABLED_MARKER
                        and not lines[start + 1].strip()
                    ),
                )
                for start, end in zip(bounds, bounds[1:])
            ),
            source=source,
        )

    def _split_header(self, lines: list[str]) -> "_HeaderSections":
        sections = _HeaderSections()
        current = ""
        for number, line in enumerate(lines, start=1):
            if match := _SCENE_HEADING.match(line):
                sections.name = match.group(1)
            elif match := _SECTION_HEADING.match(line):
                current = match.group(1).lower()
            elif current:
                sections.add(current, number, line)
        return sections

    def _parse_references(self, numbered_lines: list[tuple[int, str]], source: Path) -> tuple[ReferenceImage, ...]:
        references: dict[str, ReferenceImage] = {}
        for number, line in numbered_lines:
            if not line.strip():
                continue
            match = _REFERENCE_LINE.match(line)
            if not match:
                raise SceneFormatError(
                    f"{source}:{number}: expected '- #name: file.jpg | description', found: {line.strip()}"
                )
            alias = match.group(1).lower()
            if alias in references:
                raise SceneFormatError(f"{source}:{number}: reference #{alias} is defined twice")
            references[alias] = ReferenceImage(
                alias=alias,
                path=source.parent / match.group(2).strip().strip("\"'"),
                description=(match.group(3) or "").strip(),
                line=number,
            )
        return tuple(references.values())

    def _parse_prompt(
        self, lines: list[str], start: int, end: int, source: Path, active: bool = True
    ) -> ScenePrompt:
        title = _PROMPT_HEADING.match(lines[start]).group(1)  # type: ignore[union-attr]
        body = [(start + 1 + offset, line) for offset, line in enumerate(lines[start + 1 : end], start=1)]
        settings, text_lines = self._parse_settings(body, source, strict=False)
        text = _join_paragraph(text_lines)
        if not title:
            raise SceneFormatError(f"{source}:{start + 1}: prompt without a title")
        if not text:
            raise SceneFormatError(f"{source}:{start + 1}: prompt '{title}' has no text")
        return ScenePrompt(title=title, text=text, settings=settings, line=start + 1, active=active)

    def _parse_settings(
        self, numbered_lines: list[tuple[int, str]], source: Path, strict: bool
    ) -> tuple[SceneSettings, list[str]]:
        """Separates ``key: value`` lines from the remaining text.

        ``strict``: unknown lines are an error (``## Settings``) instead of text.
        """
        values: dict[str, object] = {}
        rest: list[str] = []
        for number, line in numbered_lines:
            match = _SETTING_LINE.match(line)
            if not match:
                if strict and line.strip():
                    raise SceneFormatError(f"{source}:{number}: unknown setting: {line.strip()}")
                rest.append(line)
                continue
            key = re.sub(r"[_ ]", "", match.group(1).lower())
            try:
                values[key] = self._convert(key, match.group(2))
            except ValueError as error:
                raise SceneFormatError(f"{source}:{number}: {error}") from error
        settings = SceneSettings(
            aspect_ratio=values.get("aspectratio"),  # type: ignore[arg-type]
            resolution=values.get("resolution"),  # type: ignore[arg-type]
            output_format=values.get("outputformat"),  # type: ignore[arg-type]
            variants=values.get("variants"),  # type: ignore[arg-type]
            media_type=values.get("mediatype"),  # type: ignore[arg-type]
            model=values.get("model"),  # type: ignore[arg-type]
            duration=values.get("duration"),  # type: ignore[arg-type]
            first_frame=values.get("firstframe"),  # type: ignore[arg-type]
            last_frame=values.get("lastframe"),  # type: ignore[arg-type]
        )
        return settings, rest

    @staticmethod
    def _convert(key: str, raw: str) -> object:
        if key == "variants":
            if not raw.strip().isdigit() or not 1 <= int(raw) <= MAX_VARIANTS:
                raise ValueError(f"variants must be a number from 1 to {MAX_VARIANTS}, not '{raw}'")
            return int(raw)
        if key == "duration":
            if not raw.strip().isdigit() or not 1 <= int(raw) <= 15:
                raise ValueError(f"duration must be a whole number from 1 to 15 seconds, not '{raw}'")
            return int(raw)
        if key == "mediatype":
            value = raw.strip().lower()
            if value not in ("image", "video"):
                raise ValueError(f"invalid value '{raw}' for media_type; allowed: image, video")
            return value
        if key in ("firstframe", "lastframe"):
            alias = raw.strip().removeprefix("#").lower()
            if not re.fullmatch(ALIAS_PATTERN, alias):
                name = "first_frame" if key == "firstframe" else "last_frame"
                raise ValueError(f"{name} expects an #alias from '## References', not '{raw}'")
            return alias
        if key == "model":
            value = raw.strip()
            if not value:
                raise ValueError("model must not be empty")
            return value
        enum_type = {"aspectratio": AspectRatio, "resolution": Resolution, "outputformat": OutputFormat}[key]
        normalized = raw.strip().upper() if enum_type is Resolution else raw.strip().lower()
        try:
            return enum_type(normalized)
        except ValueError:
            if key == "resolution":
                try:
                    return GeminiOmniResolution(raw.strip().lower())
                except ValueError:
                    pass
                try:
                    return GrokVideoResolution(raw.strip().lower())
                except ValueError:
                    pass
                try:
                    return MiniMaxResolution(raw.strip().upper())
                except ValueError:
                    allowed = ", ".join(e.value for e in Resolution)
                    allowed += ", " + ", ".join(e.value for e in GeminiOmniResolution)
                    allowed += ", " + GrokVideoResolution.P480.value + ", " + MiniMaxResolution.P768.value
                    raise ValueError(f"invalid value '{raw}' for resolution; allowed: {allowed}") from None
            allowed = ", ".join(e.value for e in enum_type)
            raise ValueError(f"invalid value '{raw}' for {key}; allowed: {allowed}") from None


class _HeaderSections:
    """Header lines, grouped by ``## Section`` (with line numbers)."""

    def __init__(self) -> None:
        self.name = ""
        self._lines: dict[str, list[tuple[int, str]]] = {}

    def add(self, section: str, number: int, line: str) -> None:
        self._lines.setdefault(section, []).append((number, line))

    def get(self, section: str) -> list[tuple[int, str]]:
        return self._lines.get(section, [])


def _join_paragraph(lines: list[str]) -> str:
    """Strips leading/trailing blank lines, keeps paragraphs."""
    return "\n".join(line.rstrip() for line in lines).strip()
