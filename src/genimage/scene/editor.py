"""Low-loss editing of the visible parts of a scene file."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

from .parser import (
    DISABLED_MARKER,
    SceneFormatError,
    SceneParser,
    _COMMENT,
    _PROMPT_HEADING,
    _REFERENCE_LINE,
    _SCENE_HEADING,
    _SECTION_HEADING,
    _SETTING_LINE,
)
from .references import ALIAS_PATTERN

SETTING_KEYS = (
    "media_type", "model", "aspect_ratio", "resolution", "output_format",
    "duration", "variants", "first_frame", "last_frame",
)


@dataclass
class EditablePrompt:
    title: str
    text: str
    active: bool = True


@dataclass
class EditableReference:
    tag: str
    path: str
    description: str = ""


class SceneDocument:
    """Keeps the original lines and replaces only the regions changed in the editor."""

    def __init__(self, markdown: str, source: Path) -> None:
        self.source = source.resolve()
        self.lines = markdown.splitlines(keepends=True)
        masked = _COMMENT.sub(lambda m: re.sub(r"[^\r\n]", " ", m.group()), markdown)
        if "<!--" in masked or "-->" in masked or any(
            "<!--" in match.group()[4:] for match in _COMMENT.finditer(markdown)
        ):
            raise ValueError("Unterminated or nested HTML comment")
        self.masked = masked.splitlines(keepends=True)
        scene = SceneParser().parse(markdown, self.source)
        starts = [i for i, line in enumerate(self.masked) if _PROMPT_HEADING.match(line.rstrip("\r\n"))]
        self.first_prompt = starts[0]
        self.prompt_ranges = list(zip(starts, starts[1:] + [len(self.lines)]))
        self.sections: dict[str, tuple[int, int]] = {}
        self.scene_line: int | None = None
        headings: list[tuple[str, int]] = []
        for i, line in enumerate(self.masked[:self.first_prompt]):
            if _SCENE_HEADING.match(line.rstrip("\r\n")):
                if self.scene_line is not None:
                    raise ValueError("Multiple Scene headings cannot be edited safely")
                self.scene_line = i
            match = _SECTION_HEADING.match(line.rstrip("\r\n"))
            if match:
                headings.append((match.group(1).lower(), i))
        for n, (name, line) in enumerate(headings):
            if name in self.sections:
                raise ValueError(f"Duplicate section '## {name}' cannot be edited safely")
            end = headings[n + 1][1] if n + 1 < len(headings) else self.first_prompt
            self.sections[name] = (line + 1, end)
        self.name = scene.name
        self.style = self._body("style")
        self.settings: dict[str, str] = {}
        self.setting_lines: dict[str, int] = {}
        if "settings" in self.sections:
            start, end = self.sections["settings"]
            for i in range(start, end):
                clean = self.masked[i].rstrip("\r\n")
                if not clean.strip():
                    continue
                match = _SETTING_LINE.match(clean)
                if not match or "<!--" in self.lines[i] or "-->" in self.lines[i]:
                    raise ValueError(f"{self.source}:{i + 1}: setting cannot be edited safely")
                key = self._key(match.group(1))
                if key in self.setting_lines:
                    raise ValueError(f"{self.source}:{i + 1}: setting {key} is defined more than once")
                self.settings[key] = match.group(2).strip()
                self.setting_lines[key] = i
        self.references: list[EditableReference] = []
        self.reference_lines: list[int] = []
        if "references" in self.sections:
            start, end = self.sections["references"]
            for i in range(start, end):
                clean = self.masked[i].rstrip("\r\n")
                if i == self.scene_line or not clean.strip():
                    continue
                match = _REFERENCE_LINE.match(clean)
                if not match:
                    raise ValueError(f"{self.source}:{i + 1}: reference cannot be edited safely")
                self.reference_lines.append(i)
                self.references.append(EditableReference(
                    match.group(1), match.group(2).strip().strip("\"'"), (match.group(3) or "").strip()
                ))
        self.prompts: list[EditablePrompt] = []
        for prompt, (start, end) in zip(scene.prompts, self.prompt_ranges):
            body_start = start + 1
            if not prompt.active:
                body_start += 1
            self.prompts.append(EditablePrompt(
                prompt.title, "".join(self.lines[body_start:end]).rstrip("\r\n"), prompt.active
            ))

    @staticmethod
    def _key(raw: str) -> str:
        normalized = re.sub(r"[_ ]", "", raw.lower())
        return next(key for key in SETTING_KEYS if key.replace("_", "") == normalized)

    def _body(self, name: str) -> str:
        if name not in self.sections:
            return ""
        start, end = self.sections[name]
        return "".join(self.lines[start:end]).rstrip("\r\n")

    def render(
        self, name: str, style: str, settings: dict[str, str],
        prompts: list[EditablePrompt], destination: Path,
        removed_prompt_indices: frozenset[int] = frozenset(),
        references: list[EditableReference] | None = None,
        removed_reference_indices: frozenset[int] = frozenset(),
    ) -> str:
        destination = destination.resolve()
        if not name.strip() or "\n" in name or "\r" in name:
            raise ValueError("The scene name must be a single, non-empty line")
        if any(index < 0 or index >= len(self.prompts) for index in removed_prompt_indices):
            raise ValueError("Invalid index for prompt to delete")
        kept_count = len(self.prompts) - len(removed_prompt_indices)
        if len(prompts) < kept_count:
            raise ValueError("Existing prompts must not be removed silently")
        if not prompts:
            raise ValueError("At least one prompt must remain")
        if references is None:
            references = self.references
        if any(index < 0 or index >= len(self.references) for index in removed_reference_indices):
            raise ValueError("Invalid index for reference to delete")
        if len(references) < len(self.references) - len(removed_reference_indices):
            raise ValueError("Existing references must not be removed silently")
        tags: set[str] = set()
        for reference in references:
            tag = reference.tag.strip().removeprefix("#")
            if not re.fullmatch(ALIAS_PATTERN, tag):
                raise ValueError(f"Invalid reference tag: {reference.tag!r}")
            if tag.lower() in tags:
                raise ValueError(f"Reference tag #{tag} is duplicated")
            tags.add(tag.lower())
            if not reference.path.strip() or any(c in reference.path for c in '\r\n|"\''):
                raise ValueError(f"Invalid file path for reference #{tag}")
            if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", reference.path.strip()):
                raise ValueError("References require a local file path, not a URL")
            if any(c in reference.description for c in "\r\n"):
                raise ValueError(f"Description for #{tag} must be a single line")
        edits: list[tuple[int, int, str]] = []
        insert_header = ""
        if name != self.name or (self.scene_line is None and destination.stem != self.name):
            if self.scene_line is None:
                if self.first_prompt == 0:
                    insert_header = f"# Scene: {name}\n\n"
                else:
                    edits.append((0, 0, f"# Scene: {name}\n\n"))
            else:
                if "<!--" in self.lines[self.scene_line]:
                    raise ValueError("Scene heading with a comment cannot be edited safely")
                edits.append((self.scene_line, self.scene_line + 1, f"# Scene: {name}\n"))
        if style != self.style:
            if "style" in self.sections:
                start, end = self.sections["style"]
                if self.scene_line is not None and start <= self.scene_line < end:
                    raise ValueError("Scene heading inside the Style section cannot be edited safely")
                edits.append((start, end, style.rstrip("\r\n") + "\n\n"))
            elif style.strip():
                insert_header += f"## Style\n{style.rstrip()}\n\n"
        added_settings: list[str] = []
        for key in SETTING_KEYS:
            value = settings.get(key, "").strip()
            if "\n" in value or "\r" in value:
                raise ValueError(f"{key} must be a single line")
            if value == self.settings.get(key, ""):
                continue
            if key in self.setting_lines:
                i = self.setting_lines[key]
                edits.append((i, i + 1, f"- {key}: {value}\n" if value else ""))
            elif value:
                added_settings.append(f"- {key}: {value}\n")
        if added_settings:
            if "settings" in self.sections:
                start, _ = self.sections["settings"]
                edits.append((start, start, "".join(added_settings)))
            else:
                insert_header += "## Settings\n" + "".join(added_settings) + "\n"
        remaining_references = iter(references)
        for index, (original, line) in enumerate(zip(self.references, self.reference_lines)):
            if index in removed_reference_indices:
                if "<!--" in self.lines[line] or "-->" in self.lines[line]:
                    raise ValueError("Reference with a comment on the same line cannot be deleted safely")
                edits.append((line, line + 1, ""))
                continue
            reference = next(remaining_references)
            moved = destination.parent != self.source.parent and not Path(reference.path.strip()).is_absolute()
            if reference != original or moved:
                if "<!--" in self.lines[line] or "-->" in self.lines[line]:
                    raise ValueError("Reference with a comment on the same line cannot be edited safely")
                edits.append((line, line + 1, self._reference_line(reference, destination)))
        extra_references = [self._reference_line(ref, destination) for ref in remaining_references]
        if extra_references:
            if "references" in self.sections:
                start, _ = self.sections["references"]
                position = self.reference_lines[-1] + 1 if self.reference_lines else start
                if position == self.first_prompt:
                    insert_header = "".join(extra_references) + insert_header
                else:
                    edits.append((position, position, "".join(extra_references)))
            else:
                insert_header += "## References\n" + "".join(extra_references) + "\n"
        if insert_header:
            edits.append((self.first_prompt, self.first_prompt, insert_header))
        remaining = iter(prompts)
        for index, (original, (start, end)) in enumerate(zip(self.prompts, self.prompt_ranges)):
            if index in removed_prompt_indices:
                edits.append((start, end, ""))
                continue
            prompt = next(remaining)
            if not prompt.title.strip() or "\n" in prompt.title or "\r" in prompt.title:
                raise ValueError("Every prompt needs a single-line title")
            if prompt.title != original.title:
                if "<!--" in self.lines[start]:
                    raise ValueError("Prompt heading with a comment cannot be edited safely")
                edits.append((start, start + 1, f"# Prompt: {prompt.title}\n"))
            if prompt.text != original.text or prompt.active != original.active:
                marker = "" if prompt.active else DISABLED_MARKER + "\n"
                edits.append((start + 1, end, marker + prompt.text.rstrip("\r\n") + "\n\n"))
        extra = ""
        for prompt in remaining:
            if not prompt.title.strip() or "\n" in prompt.title or "\r" in prompt.title:
                raise ValueError("Every prompt needs a single-line title")
            marker = "" if prompt.active else DISABLED_MARKER + "\n"
            extra += f"\n# Prompt: {prompt.title}\n{marker}{prompt.text.rstrip()}\n"
        if extra:
            edits.append((len(self.lines), len(self.lines), extra))
        lines = list(self.lines)
        for start, end, replacement in sorted(edits, key=lambda e: (e[0], e[1]), reverse=True):
            lines[start:end] = [replacement]
        result = "".join(lines)
        parsed = SceneParser().parse(result, destination)
        if style != self.style:
            expected_style = "\n".join(
                line.rstrip()
                for line in _COMMENT.sub(lambda m: "\n" * m.group().count("\n"), style).splitlines()
            ).strip()
            if parsed.style != expected_style:
                raise SceneFormatError("The Style section contains an unsupported heading")
        if len(parsed.prompts) != len(prompts) or any(
            actual.title != expected.title.strip() or actual.active != expected.active
            for actual, expected in zip(parsed.prompts, prompts)
        ):
            raise SceneFormatError("Input contains an unsupported prompt heading or marker")
        if len(parsed.references) != len(references) or any(
            actual.alias != expected.tag.strip().removeprefix("#").lower()
            or actual.description != expected.description.strip()
            or actual.path.resolve() != (self.source.parent / expected.path.strip()).resolve()
            for actual, expected in zip(parsed.references, references)
        ):
            raise SceneFormatError("References contain unsupported characters or comments")
        return result

    def _reference_line(self, reference: EditableReference, destination: Path) -> str:
        path = Path(reference.path.strip())
        if destination.parent != self.source.parent and not path.is_absolute():
            resolved = (self.source.parent / path).resolve()
            try:
                path = Path(os.path.relpath(resolved, destination.parent))
            except ValueError:
                path = resolved
        description = f" | {reference.description.strip()}" if reference.description.strip() else ""
        return f"- #{reference.tag.strip().removeprefix('#')}: {path}{description}\n"
