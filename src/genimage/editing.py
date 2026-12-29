"""Shared helpers for the editor UIs (desktop and browser)."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

from .models import (
    GEMINI_OMNI_MODEL,
    GROK_VIDEO_MODEL,
    MINIMAX_H3_MODEL,
    NANO_BANANA_2_MODEL,
    NANO_BANANA_3_MODEL,
    NANO_BANANA_PRO_MODEL,
    AspectRatio,
    GeminiOmniResolution,
    GrokVideoResolution,
    MiniMaxResolution,
    OutputFormat,
    Resolution,
    VeoModel,
)

MODELS = (
    NANO_BANANA_PRO_MODEL, NANO_BANANA_2_MODEL, NANO_BANANA_3_MODEL,
    *(model.value for model in VeoModel), GEMINI_OMNI_MODEL, GROK_VIDEO_MODEL, MINIMAX_H3_MODEL,
)
FIELDS = (
    ("media_type", "Media type", ("image", "video")),
    ("model", "Model", MODELS),
    ("aspect_ratio", "Aspect ratio", tuple(x.value for x in AspectRatio)),
    ("resolution", "Resolution", tuple(dict.fromkeys(
        [x.value for x in Resolution] + [x.value for x in GeminiOmniResolution]
        + [x.value for x in GrokVideoResolution] + [x.value for x in MiniMaxResolution]
    ))),
    ("output_format", "File format", tuple(x.value for x in OutputFormat)),
    ("duration", "Duration (seconds)", ()),
    ("variants", "Variants", ()),
)


def save_document(path: Path, content: str) -> None:
    """Replaces the target file only once the content has been fully written."""
    temp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="", dir=path.parent, delete=False,
            prefix=".genimage-", suffix=".tmp",
        ) as file:
            temp_path = Path(file.name)
            file.write(content)
        os.replace(temp_path, path)
    finally:
        if temp_path is not None and temp_path.exists():
            temp_path.unlink()


def cli_command(path: Path, dry_run: bool, txt: bool = False, compare_prices: bool = False) -> list[str]:
    if txt and not dry_run:
        raise ValueError("Text output requires a dry run")
    command = [sys.executable, "-u", "-m", "genimage.cli", str(path)]
    if compare_prices:
        command.append("--compare-prices")
        return command
    if dry_run:
        command.append("--dry-run")
    if txt:
        command.append("--txt")
    return command
