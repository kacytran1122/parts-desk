"""One photo's camera, as an app or a phone can report it next to the photo."""
from __future__ import annotations

import math

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator

MAX_IMAGE_EDGE = 20_000
MIN_FOCAL, MAX_FOCAL = 0.1, 100  # times the longer side of the image; OpenCV's solver fails far outside
ROTATION_TOLERANCE = 1e-2
MAX_CAMERA_DISTANCE = 1_000.0  # metres from the world origin
MIN_GRAVITY, MAX_GRAVITY = 1e-6, 1_000.0

Row = tuple[float, float, float, float]


class CameraPose(BaseModel):
    """One photo's pinhole camera.

    Pixels for the image and focal length, metres for the pose. Camera axes are x right,
    y down, z forward. `gravity` is the downward direction in world axes, kept as a unit vector.
    """

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True, allow_inf_nan=False)

    width: int = Field(ge=1, le=MAX_IMAGE_EDGE)
    height: int = Field(ge=1, le=MAX_IMAGE_EDGE)
    fx: float
    fy: float
    cx: float = Field(ge=0)
    cy: float = Field(ge=0)
    camera_to_world: tuple[Row, Row, Row, Row]
    gravity: tuple[float, float, float] | None = None

    @field_validator("fx", "fy")
    @classmethod
    def _of_a_real_lens(cls, value: float, info: ValidationInfo) -> float:
        longest = max(info.data.get("width", 0), info.data.get("height", 0))
        if longest and not MIN_FOCAL * longest <= value <= MAX_FOCAL * longest:
            raise ValueError("The focal length must fit the size of the image.")
        return value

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
        if not rigid or np.abs(matrix[:3, 3]).max() > MAX_CAMERA_DISTANCE:
            raise ValueError("The pose must be a rotation and a nearby position.")
        return value

    @field_validator("gravity")
    @classmethod
    def _has_a_direction(cls, value: tuple[float, float, float] | None) -> tuple[float, float, float] | None:
        if value is None:
            return None
        length = math.hypot(*value)
        if not MIN_GRAVITY < length < MAX_GRAVITY:
            raise ValueError("Gravity needs a direction.")
        x, y, z = (component / length for component in value)
        return x, y, z
