"""Handling of already existing output files."""

from __future__ import annotations

from pathlib import Path

EXISTING_MODES = ("suffix", "skip", "overwrite")


def existing_outputs(output_dir: Path, stem: str) -> list[Path]:
    """Files for ``stem``: ``stem.*`` and ``stem_*.*`` (multiple result URLs)."""
    if not output_dir.is_dir():
        return []
    return [p for p in output_dir.iterdir() if p.stem == stem or p.stem.startswith(f"{stem}_")]


def free_stem(output_dir: Path, stem: str) -> str:
    """``stem`` if free, otherwise ``stem-2``, ``stem-3``, ..."""
    if not existing_outputs(output_dir, stem):
        return stem
    n = 2
    while existing_outputs(output_dir, f"{stem}-{n}"):
        n += 1
    return f"{stem}-{n}"
