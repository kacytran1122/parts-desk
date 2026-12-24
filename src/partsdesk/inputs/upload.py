"""Uploaded photos, each with an optional camera pose as JSON. Both are untrusted data."""
from __future__ import annotations

from dataclasses import dataclass

from fastapi import UploadFile
from pydantic import ValidationError

from partsdesk.geometry.camera import CameraPose
from partsdesk.vision.images import MAX_BYTES

MAX_POSE_BYTES = 16 * 1024
PHOTO_TOO_LARGE = "Use a JPEG or PNG under 12 MB."


class UploadTooLarge(ValueError):
    """The photo is over the size limit; the message is safe to show the operator."""


class CameraPoseError(ValueError):
    """The camera pose cannot be used; the message never repeats submitted text."""


@dataclass(frozen=True)
class UploadedPhoto:
    data: bytes
    camera: CameraPose | None


def parse_camera(raw: str) -> CameraPose:
    if len(raw.encode("utf-8", "replace")) > MAX_POSE_BYTES:
        raise CameraPoseError("The camera pose is too large.")
    try:
        return CameraPose.model_validate_json(raw)
    except ValidationError as error:
        # Only our own field names are repeated. Unknown keys and values came from the upload.
        fields = sorted({str(item["loc"][0]) for item in error.errors(include_input=False, include_url=False)
                         if item["loc"] and item["loc"][0] in CameraPose.model_fields})
        detail = f" Check: {', '.join(fields)}." if fields else " Send one JSON object with only the known fields."
        raise CameraPoseError("The camera pose is not valid." + detail) from None


async def read_upload(photo: UploadFile, camera: str | None = None) -> UploadedPhoto:
    data = await photo.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise UploadTooLarge(PHOTO_TOO_LARGE)
    return UploadedPhoto(data, parse_camera(camera) if camera and camera.strip() else None)
