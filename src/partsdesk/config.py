"""Settings from the environment. Values are never logged or returned by the API."""
from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

MIN_TOKEN_LENGTH = 24
MIN_QR_WIDTH, MAX_QR_WIDTH = 5, 500  # millimetres
DATABASE_NAME = "parts-desk-2.sqlite3"  # a new name, so a version 1 database is never opened


def _number(text: str) -> float | None:
    """Text that is no number becomes NaN, which `problems` reports."""
    try:
        return float(text) if text else None
    except ValueError:
        return math.nan


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    ops_token: str = ""
    part_model: Path | None = None
    qr_width_mm: float | None = None  # of the printed training codes, without their white border

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> Settings:
        def value(name: str) -> str:
            return env.get(name, "").strip()

        def path(name: str) -> Path | None:
            return Path(value(name)) if value(name) else None

        return cls(data_dir=path("PARTS_DESK_DATA_DIR") or Path("data"), ops_token=value("PARTS_DESK_OPS_TOKEN"),
                   part_model=path("PARTS_DESK_PART_MODEL"),
                   qr_width_mm=_number(value("PARTS_DESK_QR_WIDTH_MM")))

    @property
    def db_path(self) -> Path:
        return self.data_dir / DATABASE_NAME

    @property
    def evidence_dir(self) -> Path:
        return self.data_dir / "evidence"

    def problems(self) -> tuple[str, ...]:
        """Configuration problems that block a safe start (no values included)."""
        checks = (
            (0 < len(self.ops_token) < MIN_TOKEN_LENGTH,
             f"PARTS_DESK_OPS_TOKEN must be at least {MIN_TOKEN_LENGTH} characters."),
            (self.part_model is not None and not self.part_model.is_file(),
             "PARTS_DESK_PART_MODEL does not point to a file."),
            (self.qr_width_mm is not None and not MIN_QR_WIDTH <= self.qr_width_mm <= MAX_QR_WIDTH,
             f"PARTS_DESK_QR_WIDTH_MM must be a number of millimetres from {MIN_QR_WIDTH} to {MAX_QR_WIDTH}."),
        )
        return tuple(message for wrong, message in checks if wrong)
