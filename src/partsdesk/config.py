"""Settings from the environment. Values are never logged or returned by the API."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

MIN_TOKEN_LENGTH = 24
DATABASE_NAME = "parts-desk-2.sqlite3"  # a new name, so a version 1 database is never opened


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    ops_token: str = ""

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> Settings:
        def value(name: str) -> str:
            return env.get(name, "").strip()

        return cls(data_dir=Path(value("PARTS_DESK_DATA_DIR") or "data"), ops_token=value("PARTS_DESK_OPS_TOKEN"))

    @property
    def db_path(self) -> Path:
        return self.data_dir / DATABASE_NAME

    @property
    def evidence_dir(self) -> Path:
        return self.data_dir / "evidence"

    def problems(self) -> tuple[str, ...]:
        """Configuration problems that block a safe start (no values included)."""
        if self.ops_token and len(self.ops_token) < MIN_TOKEN_LENGTH:
            return (f"PARTS_DESK_OPS_TOKEN must be at least {MIN_TOKEN_LENGTH} characters.",)
        return ()
