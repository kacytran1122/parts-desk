"""Uploaded photos, each with an optional camera pose as JSON. Both are untrusted data."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from fastapi import UploadFile
from pydantic import BaseModel, ConfigDict, Field, ValidationError, ValidationInfo, field_validator

from partsdesk.vision.images import MAX_BYTES

MAX_POSE_BYTES = 16 * 1024
MAX_IMAGE_EDGE = 20_000
MAX_FOCAL_PIXELS = 1_000_000.0
ROTATION_TOLERANCE = 1e-2
MIN_GRAVITY_LENGTH = 1e-6

Row = tuple[float, float, float, float]


class UploadTooLarge(ValueError):
    """The photo is over the size limit; the message is safe to show the operator."""


class CameraPoseError(ValueError):
    """The camera pose cannot be used; the message never repeats submitted text."""


class CameraPose(BaseModel):
    """One photo's pinhole camera.

    Pixels for the image and focal length, metres for the pose. Camera axes are x right,
    y down, z forward. `gravity` is the downward direction in world axes.
    """

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True, allow_inf_nan=False)

    width: int = Field(ge=1, le=MAX_IMAGE_EDGE)
    height: int = Field(ge=1, le=MAX_IMAGE_EDGE)
    fx: float = Field(gt=0, le=MAX_FOCAL_PIXELS)
    fy: float = Field(gt=0, le=MAX_FOCAL_PIXELS)
    cx: float = Field(ge=0)
    cy: float = Field(ge=0)
    camera_to_world: tuple[Row, Row, Row, Row]
    gravity: tuple[float, float, float] | None = None

    @field_validator("cx", "cy")
    @classmethod
    def _inside_the_image(cls, value: float, info: ValidationInfo) -> float:
        edge = info.data.get("width" if info.field_name == "cx" else "height")
        if edge is not None and value > edge:
            raise ValueError("The principal point must be inside the image.")
        return value

    @field_validator("camera_to_world")
    @classmethod
    def _rigid(cls, value: tuple[Row, Row, Row, Row]) -> tuple[Row, Row, Row, Row]:
        matrix = np.asarray(value)
        rotation = matrix[:3, :3]
        with np.errstate(all="ignore"):
            orthonormal = np.allclose(rotation @ rotation.T, np.eye(3), atol=ROTATION_TOLERANCE)
            rigid = orthonormal and np.linalg.det(rotation) > 0 and np.allclose(matrix[3], (0, 0, 0, 1))
        if not rigid:
            raise ValueError("The pose must be a rotation and a translation.")
        return value

    @field_validator("gravity")
    @classmethod
    def _has_a_direction(cls, value: tuple[float, float, float] | None) -> tuple[float, float, float] | None:
        if value is not None and np.linalg.norm(value) < MIN_GRAVITY_LENGTH:
            raise ValueError("Gravity needs a direction.")
        return value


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
        raise UploadTooLarge("Use a JPEG or PNG under 12 MB.")
    return UploadedPhoto(data, parse_camera(camera) if camera and camera.strip() else None)
