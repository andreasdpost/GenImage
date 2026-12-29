"""Translation between data models and the kie.ai JSON format.

Dictionaries exist only here, at the network boundary. The rest of the code
works exclusively with the dataclasses from ``genimage.models``.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from ..models import (
    NANO_BANANA_3_MODEL,
    CreatedTask,
    CreateTaskRequest,
    GeminiOmniTaskRequest,
    GrokVideoTaskRequest,
    MiniMaxH3TaskRequest,
    TaskDetail,
    TaskState,
    UploadedFile,
    Veo3TaskRequest,
)

JsonObject = dict[str, Any]


def create_task_request_to_json(
    request: CreateTaskRequest
    | Veo3TaskRequest
    | GeminiOmniTaskRequest
    | GrokVideoTaskRequest
    | MiniMaxH3TaskRequest,
) -> JsonObject:
    """Builds the request body for ``createTask``."""
    if isinstance(request, MiniMaxH3TaskRequest):
        return _minimax_task_request_to_json(request)
    if isinstance(request, GrokVideoTaskRequest):
        return _grok_video_task_request_to_json(request)
    if isinstance(request, GeminiOmniTaskRequest):
        return _gemini_omni_task_request_to_json(request)
    if isinstance(request, Veo3TaskRequest):
        return _veo_task_request_to_json(request)
    body: JsonObject = {
        "model": request.model,
        "input": {
            "prompt": request.input.prompt,
            "image_input": list(request.input.image_urls),
            "aspect_ratio": request.input.aspect_ratio.value,
            "resolution": request.input.resolution.value,
        },
    }
    if request.model == NANO_BANANA_3_MODEL:
        body["input"]["background"] = request.input.background.value
    else:
        body["input"]["output_format"] = request.input.output_format.value
    if request.callback_url:
        body["callBackUrl"] = request.callback_url
    return body


def _gemini_omni_task_request_to_json(request: GeminiOmniTaskRequest) -> JsonObject:
    video = request.input
    input_body: JsonObject = {
        "prompt": video.prompt,
        "aspect_ratio": video.aspect_ratio,
        "resolution": video.resolution.value,
    }
    optional_fields: dict[str, Any] = {
        "duration": video.duration,
        "seeds": video.seeds,
        "image_urls": list(video.image_urls) or None,
        "character_ids": list(video.character_ids) or None,
        "first_frame_url": video.first_frame_url,
        "last_frame_url": video.last_frame_url,
        "video_list": list(video.video_list) or None,
    }
    input_body.update({key: value for key, value in optional_fields.items() if value is not None})
    body: JsonObject = {"model": request.model, "input": input_body}
    if request.callback_url:
        body["callBackUrl"] = request.callback_url
    return body


def _minimax_task_request_to_json(request: MiniMaxH3TaskRequest) -> JsonObject:
    video = request.input
    input_body: JsonObject = {
        "prompt": video.prompt,
        "duration": video.duration,
        "resolution": video.resolution.value,
    }
    optional_fields: dict[str, Any] = {
        "aspect_ratio": video.aspect_ratio,
        "first_frame_url": video.first_frame_url,
        "last_frame_url": video.last_frame_url,
        "reference_image_urls": list(video.reference_image_urls) or None,
        "reference_video_urls": list(video.reference_video_urls) or None,
        "reference_audio_urls": list(video.reference_audio_urls) or None,
    }
    input_body.update({key: value for key, value in optional_fields.items() if value is not None})
    body: JsonObject = {"model": request.model, "input": input_body}
    if request.callback_url:
        body["callBackUrl"] = request.callback_url
    return body


def _grok_video_task_request_to_json(request: GrokVideoTaskRequest) -> JsonObject:
    video = request.input
    input_body: JsonObject = {
        "image_urls": list(video.image_urls),
        "aspect_ratio": video.aspect_ratio,
        "resolution": video.resolution.value,
        "duration": video.duration,
    }
    optional_fields: dict[str, Any] = {
        "prompt": video.prompt or None,
        "first_frame_url": video.first_frame_url,
        "last_frame_url": video.last_frame_url,
        "loop_url": video.loop_url,
        "keyframes": [{"url": k.url, "timestamp_s": k.timestamp_s} for k in video.keyframes] or None,
        "enable_audio": video.enable_audio,
    }
    input_body.update({key: value for key, value in optional_fields.items() if value is not None})
    body: JsonObject = {"model": request.model, "input": input_body}
    if request.callback_url:
        body["callBackUrl"] = request.callback_url
    return body


def _veo_task_request_to_json(request: Veo3TaskRequest) -> JsonObject:
    video = request.input
    input_body: JsonObject = {
        "prompt": video.prompt,
        "image_urls": list(video.image_urls),
        "model": video.model.value,
        "aspect_ratio": video.aspect_ratio,
    }
    optional_fields = {
        "duration": video.duration,
        "generation_type": video.generation_type.value if video.generation_type else None,
        "watermark": video.watermark,
        "enable_translation": video.enable_translation,
    }
    input_body.update({key: value for key, value in optional_fields.items() if value is not None})
    body: JsonObject = {"model": request.model, "input": input_body}
    if request.callback_url:
        body["callBackUrl"] = request.callback_url
    return body


def created_task_from_json(data: JsonObject) -> CreatedTask:
    return CreatedTask(task_id=data["taskId"])


def task_detail_from_json(data: JsonObject) -> TaskDetail:
    return TaskDetail(
        task_id=data["taskId"],
        model=data.get("model", ""),
        state=TaskState(data["state"]),
        result_urls=_parse_result_urls(data.get("resultJson")),
        fail_code=data.get("failCode") or None,
        fail_message=data.get("failMsg") or None,
        credits_consumed=data.get("creditsConsumed"),
        cost_time_seconds=data.get("costTime"),
        created_at=_from_millis(data.get("createTime")),
        completed_at=_from_millis(data.get("completeTime")),
    )


def uploaded_file_from_json(data: JsonObject) -> UploadedFile:
    return UploadedFile(
        file_name=data["fileName"],
        file_path=data.get("filePath", ""),
        download_url=data["downloadUrl"],
        file_size=int(data.get("fileSize", 0)),
        mime_type=data.get("mimeType", ""),
    )


def _parse_result_urls(result_json: str | None) -> tuple[str, ...]:
    # resultJson is a JSON *string* inside the JSON body.
    if not result_json:
        return ()
    return tuple(json.loads(result_json).get("resultUrls", []))


def _from_millis(value: int | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromtimestamp(value / 1000, tz=timezone.utc)
