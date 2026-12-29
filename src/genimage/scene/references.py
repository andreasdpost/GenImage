"""Resolves ``#alias`` references in the prompt into numbered reference images.

The model doesn't know our names; it only sees the images in the order of
``image_input`` ("reference image 1, 2, ..."). Therefore:

1. Find all ``#alias`` in the prompt, in order of first occurrence.
2. Send only these images, in exactly this order.
3. Rewrite the text: first occurrence -> ``<description> (reference image N)``,
   further occurrences -> ``<description>``. Capitalized at the start of a sentence.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from .models import ReferenceImage

ALIAS_PATTERN = r"[A-Za-z][A-Za-z0-9_]*(?:-[A-Za-z0-9_]+)*"
# No match inside a word, in "##" or for "#1".
_ALIAS_IN_TEXT = re.compile(rf"(?<![\w#])#({ALIAS_PATTERN})")
_SENTENCE_END = re.compile(r"(^|[.!?\n])\s*$")


@dataclass(frozen=True)
class ResolvedReference:
    """A reference image used in the prompt, with its position in the request."""

    position: int
    reference: ReferenceImage


@dataclass(frozen=True)
class ResolvedPrompt:
    """Result of the resolution.

    Attributes:
        text: Prompt with aliases replaced, exactly as it is sent.
        references: Used images in request order (position 1, 2, ...).
    """

    text: str
    references: tuple[ResolvedReference, ...]

    @property
    def paths(self) -> tuple[Path, ...]:
        return tuple(r.reference.path for r in self.references)


class UnknownReferenceError(ValueError):
    """The prompt uses an ``#alias`` that is not listed in ``## References``."""


class ReferenceResolver:
    """Replaces ``#alias`` with description + image number."""

    def __init__(self, references: tuple[ReferenceImage, ...]) -> None:
        self._by_alias = {r.alias: r for r in references}

    def get(self, alias: str) -> ReferenceImage:
        try:
            return self._by_alias[alias.lower()]
        except KeyError:
            raise UnknownReferenceError(f"unknown reference #{alias} (not defined in '## References')") from None

    def resolve(self, prompt: str, numbered: bool = True) -> ResolvedPrompt:
        """``numbered=False``: insert only the description, no image numbers (no reference mode)."""
        unknown = sorted(used_aliases(prompt) - self._by_alias.keys())
        if unknown:
            raise UnknownReferenceError(
                "unknown reference(s): " + ", ".join(f"#{a}" for a in unknown)
                + " (not defined in '## References')"
            )

        positions: dict[str, int] = {}

        def replace(match: re.Match[str]) -> str:
            reference = self._by_alias[match.group(1).lower()]
            label = reference.label
            if _SENTENCE_END.search(prompt[: match.start()]):
                label = label[:1].upper() + label[1:]
            if not numbered or reference.alias in positions:
                return label
            positions[reference.alias] = len(positions) + 1
            return f"{label} (reference image {positions[reference.alias]})"

        text = _ALIAS_IN_TEXT.sub(replace, prompt)
        return ResolvedPrompt(
            text=text,
            references=tuple(
                ResolvedReference(position, self._by_alias[alias]) for alias, position in positions.items()
            ),
        )


def used_aliases(text: str) -> set[str]:
    """All ``#alias`` (lowercase) occurring in ``text``."""
    return {m.group(1).lower() for m in _ALIAS_IN_TEXT.finditer(text)}


def remove_alias(text: str, alias: str) -> str:
    """Removes all ``#alias`` occurrences along with directly following whitespace."""
    pattern = re.compile(rf"(?<![\w#])#{re.escape(alias)}(?![\w-])[ \t]*", re.IGNORECASE)
    return pattern.sub("", text)
