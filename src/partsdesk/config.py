"""Settings from the environment. Values are never logged or returned by the API."""
from __future__ import annotations

import math
import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

MIN_TOKEN_LENGTH = 24
MIN_QR_WIDTH, MAX_QR_WIDTH = 5, 500  # millimetres
BOXER_PROGRAM = "run_boxer.py"
DATABASE_NAME = "parts-desk-2.sqlite3"  # a new name, so a version 1 database is never opened
POSTGRES = ("postgresql://", "postgres://")
SWITCH = {"": False, "0": False, "1": True}


class SizeMethod(StrEnum):
    QR = "qr"
    BOXER = "boxer"


def _number(text: str) -> float | None:
    """Text that is no number becomes NaN, which `problems` reports."""
    try:
        return float(text) if text else None
    except ValueError:
        return math.nan


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    ops_token: str = field(default="", repr=False)
    database_url: str = field(default="", repr=False)  # cases and photos go to this Postgres, not to the data folder
    part_model: Path | None = None
    size_method: str = SizeMethod.QR
    qr_width_mm: float | None = None  # of the printed training codes, without their white border
    boxer_dir: Path | None = None
    boxer_python: Path | None = None
    public_demo: bool | None = False  # no sign-in, and nothing is kept. None: the word was not understood

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> Settings:
        def value(name: str) -> str:
            return env.get(name, "").strip()

        def path(name: str) -> Path | None:
            return Path(value(name)) if value(name) else None

        return cls(data_dir=path("PARTS_DESK_DATA_DIR") or Path("data"), ops_token=value("PARTS_DESK_OPS_TOKEN"),
                   database_url=value("PARTS_DESK_DATABASE_URL"), part_model=path("PARTS_DESK_PART_MODEL"),
                   size_method=value("PARTS_DESK_SIZE_METHOD") or SizeMethod.QR,
                   qr_width_mm=_number(value("PARTS_DESK_QR_WIDTH_MM")),
                   boxer_dir=path("PARTS_DESK_BOXER_DIR"), boxer_python=path("PARTS_DESK_BOXER_PYTHON"),
                   public_demo=SWITCH.get(value("PARTS_DESK_PUBLIC_DEMO")))

    @property
    def db_path(self) -> Path:
        return self.data_dir / DATABASE_NAME

    @property
    def evidence_dir(self) -> Path:
        return self.data_dir / "evidence"

    def problems(self) -> tuple[str, ...]:
        """Configuration problems that block a safe start (no values included)."""
        with_boxer = self.size_method == SizeMethod.BOXER
        checks = (
            (self.public_demo is None, "PARTS_DESK_PUBLIC_DEMO must be 1, or empty."),
            (bool(self.public_demo and (self.ops_token or self.database_url)),
             "PARTS_DESK_PUBLIC_DEMO has no sign-in and keeps nothing. Remove PARTS_DESK_OPS_TOKEN and "
             "PARTS_DESK_DATABASE_URL, or the demo."),
            (0 < len(self.ops_token) < MIN_TOKEN_LENGTH,
             f"PARTS_DESK_OPS_TOKEN must be at least {MIN_TOKEN_LENGTH} characters."),
            (self.database_url != "" and not self.database_url.startswith(POSTGRES),
             f"PARTS_DESK_DATABASE_URL must start with {POSTGRES[0]}."),
            (self.part_model is not None and not self.part_model.is_file(),
             "PARTS_DESK_PART_MODEL does not point to a file."),
            (self.size_method not in SizeMethod, "PARTS_DESK_SIZE_METHOD must be qr or boxer."),
            (self.qr_width_mm is not None and not MIN_QR_WIDTH <= self.qr_width_mm <= MAX_QR_WIDTH,
             f"PARTS_DESK_QR_WIDTH_MM must be a number of millimetres from {MIN_QR_WIDTH} to {MAX_QR_WIDTH}."),
            (with_boxer and not (self.boxer_dir and (self.boxer_dir / BOXER_PROGRAM).is_file()),
             f"PARTS_DESK_BOXER_DIR does not point to a folder with {BOXER_PROGRAM}."),
            (with_boxer and not (self.boxer_python and self.boxer_python.is_file()
                                 and os.access(self.boxer_python, os.X_OK)),
             "PARTS_DESK_BOXER_PYTHON does not point to a program."),
            (with_boxer and (self.part_model is None or self.qr_width_mm is None),
             "PARTS_DESK_SIZE_METHOD=boxer also needs PARTS_DESK_PART_MODEL and PARTS_DESK_QR_WIDTH_MM."),
        )
        return tuple(message for wrong, message in checks if wrong)
