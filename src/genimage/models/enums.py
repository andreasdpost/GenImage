"""Allowed value ranges of the kie.ai API as enums.

Enums instead of free-form strings: typos are caught when the request is
created rather than as a ``422`` from the server.
"""

from enum import Enum


class AspectRatio(str, Enum):
    """Aspect ratio of the generated image (``input.aspect_ratio``)."""

    SQUARE = "1:1"
    PORTRAIT_2_3 = "2:3"
    LANDSCAPE_3_2 = "3:2"
    PORTRAIT_1_4 = "1:4"
    LANDSCAPE_4_1 = "4:1"
    PORTRAIT_1_8 = "1:8"
    LANDSCAPE_8_1 = "8:1"
    PORTRAIT_3_4 = "3:4"
    LANDSCAPE_4_3 = "4:3"
    PORTRAIT_4_5 = "4:5"
    LANDSCAPE_5_4 = "5:4"
    PORTRAIT_9_16 = "9:16"
    LANDSCAPE_16_9 = "16:9"
    ULTRAWIDE_21_9 = "21:9"
    AUTO = "auto"


class Resolution(str, Enum):
    """Output resolution (``input.resolution``)."""

    R1K = "1K"
    R2K = "2K"
    R4K = "4K"
    R8K = "8K"


class Background(str, Enum):
    """Image background (``input.background``, Nano Banana 3 only)."""

    AUTO = "auto"
    TRANSPARENT = "transparent"
    OPAQUE = "opaque"


class OutputFormat(str, Enum):
    """File format of the result (``input.output_format``)."""

    PNG = "png"
    JPG = "jpg"


class TaskState(str, Enum):
    """Lifecycle of a task (``data.state`` from ``recordInfo``)."""

    WAITING = "waiting"
    QUEUING = "queuing"
    GENERATING = "generating"
    SUCCESS = "success"
    FAIL = "fail"

    @property
    def is_final(self) -> bool:
        """``True`` if the state can no longer change."""
        return self in (TaskState.SUCCESS, TaskState.FAIL)
