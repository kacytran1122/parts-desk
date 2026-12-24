"""Request bodies. Field constraints reject anything outside the training workflow."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from partsdesk.domain import CaptureKind


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NewInspection(Strict):
    training_case: Literal["judging", "rehearsal"] = "judging"


class FixtureRequest(Strict):
    variant: Literal["tag", "missing", "clean", "cropped", "mismatch", "adversarial", "part"]

    @property
    def kind(self) -> CaptureKind:
        return {"tag": CaptureKind.TAG, "part": CaptureKind.PART}.get(self.variant, CaptureKind.CERTIFICATE)

    @property
    def file_name(self) -> str:
        return "part.jpg" if self.kind is CaptureKind.PART else f"{self.variant}.png"


class Confirmation(Strict):
    part: str | None = Field(None, max_length=24, pattern=r"^[A-Za-z0-9-]+$")
    serial: str | None = Field(None, max_length=18, pattern=r"^[A-Za-z0-9]+$")
