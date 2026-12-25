"""Was the same part here before? Looks through the inspections that are stored already."""
from __future__ import annotations

from partsdesk.domain import Capture, Earlier, Inspection
from partsdesk.rules import review_status
from partsdesk.storage import repository as repo
from partsdesk.storage.database import Connection

RECALLED = 3  # the newest ones; a longer list would help nobody


def recall(db: Connection, now: Inspection, tag: Capture | None) -> tuple[Earlier, ...]:
    """Earlier inspections with the same part and serial number, the newest first."""
    if tag is None or not (tag.effective.part and tag.effective.serial):
        return ()
    return tuple(Earlier(item.id, item.created_at, review_status(repo.list_findings(db, item.id)))
                 for item in repo.earlier_inspections(db, now, tag.effective, RECALLED))
