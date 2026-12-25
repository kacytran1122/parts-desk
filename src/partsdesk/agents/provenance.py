"""Attribute a byte-identical published file after recognition. Never feed this data to a model."""

import hashlib
import json
from functools import lru_cache
from pathlib import Path

from partsdesk.agents.finding import Agent, AgentFinding, Subject


@lru_cache(maxsize=1)
def _sources() -> dict:
    return json.loads(Path(__file__).with_name("sources.json").read_text(encoding="utf-8"))


def attribute(photo: bytes) -> tuple[AgentFinding, ...]:
    row = _sources().get(hashlib.sha256(photo).hexdigest())
    if not row:
        return ()
    fields = tuple(f"{key}\t{value}" for key, value in row["fields"].items())
    return (AgentFinding(Agent.CATALOG, Subject.PHOTO_SOURCE,
                         "This file matches a published photo. The record describes the pictured example only.",
                         "Published photo SHA-256", row["title"], text=(row["record"], *fields)),)
