"""Application layer behind the HTTP API.

Slow image analysis runs before the write transaction. Each state change, its capture
record, its event, and the recomputed findings commit together.
"""
from __future__ import annotations

import logging
import re
import time
import uuid
from collections.abc import Callable, Collection
from dataclasses import dataclass, replace
from itertools import takewhile

from partsdesk.agents.examiner import Examination, Examiner, PartPhotosUnavailable
from partsdesk.agents.finding import AgentFinding, EvidenceCrop, Subject
from partsdesk.agents.judge import Judgement, judge
from partsdesk.agents.planner import Situation, count_tries, make_plan
from partsdesk.agents.reflection import reflect
from partsdesk.domain import (Capture, CaptureKind, CaptureSource, CaptureStatus, Identifiers, Inspection, Result,
                              RuleRevision, Stage, Visibility)
from partsdesk.geometry.base import PhotoFacts
from partsdesk.memory.lessons import lessons
from partsdesk.memory.recall import recall
from partsdesk.report import Snapshot
from partsdesk.rules import evaluate, issuer_request_draft, review_status
from partsdesk.storage import repository as repo
from partsdesk.storage.database import Connection, Database, NoAnswer, StorageUnavailable
from partsdesk.storage.evidence import EvidenceError, EvidenceStore, StoredFile
from partsdesk.storage.repository import NotFound
from partsdesk.vision.certificate import CertificateReading, read_certificate
from partsdesk.vision.images import CaptureError, image_type
from partsdesk.vision.part_photo import PartReading
from partsdesk.vision.qr import TagReading, read_tag
from partsdesk.workflow import Command, WorkflowError, can_capture, next_stage

__all__ = ["CaptureError", "CorrectionError", "InspectionService", "NotFound", "PartPhotosUnavailable",
           "StaleCapture", "WorkflowError"]

log = logging.getLogger("partsdesk")
_PART = re.compile(r"[A-Z0-9-]{1,24}")
_SERIAL = re.compile(r"[A-Z0-9]{1,18}")
MAX_CAPTURES = 40  # per inspection, so one case cannot grow without end
CROP_NAME = "crop.png"
SOURCE_LABELS = {CaptureSource.FIXTURE: "Training fixture", CaptureSource.UPLOAD: "Inspector upload"}
# "Part confirmed" would read like an approval. The inspector confirms a photo, never the part.
CONFIRMED = {CaptureKind.TAG: "Tag", CaptureKind.CERTIFICATE: "Certificate", CaptureKind.PART: "Part photo"}
REJECTED = {**CONFIRMED, CaptureKind.TAG: "Tag reading", CaptureKind.CERTIFICATE: "Certificate reading"}


class CorrectionError(ValueError):
    """An inspector correction is not a valid identifier."""


class StaleCapture(Exception):
    """A confirmation or retake targeted a capture that is no longer the active candidate."""


@dataclass(frozen=True)
class _Evidence:
    """One photo's files after they were saved, and the findings that now refer to them."""

    original: StoredFile
    crop: StoredFile | None
    findings: tuple[AgentFinding, ...]
    refs: frozenset[str]


def _normalize(value: str, pattern: re.Pattern[str]) -> str:
    cleaned = value.strip().upper()
    if not pattern.fullmatch(cleaned):
        raise CorrectionError("Corrections may contain only letters, digits, and dashes.")
    return cleaned


def merge_corrections(raw: Identifiers, corrections: Identifiers | None) -> Identifiers:
    if corrections is None:
        return raw
    part = _normalize(corrections.part, _PART) if corrections.part else raw.part
    serial = _normalize(corrections.serial, _SERIAL) if corrections.serial else raw.serial
    return Identifiers(part, serial, raw.description)


def _shows_its_tag(photo: Capture) -> bool:
    """A photo of the part has numbers when exactly one readable tag lies beside it."""
    return photo.kind is CaptureKind.PART and None not in (photo.raw.part, photo.raw.serial)


def _with_its_tag(photo: Capture) -> tuple[Capture, Capture]:
    """A confirmed photo of the part, and the tag in it as a reading of its own. Corrections are about the tag."""
    tag = replace(photo, id=uuid.uuid4().hex[:16], kind=CaptureKind.TAG, reason="Read from the photo of the part.",
                  crop_sha256=None, crop_ref=None, agent_findings=())
    return replace(photo, confirmed=photo.raw), tag


def _unreadable(kind: CaptureKind) -> str:
    """The event for a photo that could not be read. It leaves no other record."""
    return f"{kind}_unreadable"


def _count_unreadable(now: Snapshot, kind: CaptureKind) -> int:
    """Photos of this kind that could not be read since the last confirmed photo."""
    latest = takewhile(lambda event: event.type != "capture_confirmed", reversed(now.events))
    return sum(event.type == _unreadable(kind) for event in latest)


class InspectionService:
    def __init__(self, database: Database, evidence: EvidenceStore, rule: RuleRevision,
                 clock: Callable[[], float] = time.time,
                 tag_reader: Callable[[bytes], TagReading] = read_tag,
                 certificate_reader: Callable[[bytes], CertificateReading] = read_certificate,
                 part_reader: Callable[[bytes, PhotoFacts], PartReading] | None = None) -> None:
        with database.transaction() as db:
            repo.add_rule(db, rule)
        self._db, self._evidence, self._rule, self._clock = database, evidence, rule, clock
        self._examiner = Examiner(tag_reader, certificate_reader, part_reader)

    @property
    def reads_part_photos(self) -> bool:
        return self._examiner.can_examine(CaptureKind.PART)

    # Reads -----------------------------------------------------------------

    def snapshot(self, inspection_id: str) -> Snapshot:
        with self._db.reading() as db:
            return self._snapshot(db, inspection_id)

    def events_after(self, inspection_id: str, after: int) -> tuple:
        with self._db.reading() as db:
            repo.get_inspection(db, inspection_id)
            return repo.list_events(db, inspection_id, after)

    def evidence(self, inspection_id: str, capture_id: str, view: str) -> bytes:
        with self._db.reading() as db:
            item = repo.get_capture(db, inspection_id, capture_id)
        return self._read(item.original_ref if view == "original" else item.crop_ref)

    def finding_crop(self, inspection_id: str, capture_id: str, subject: Subject) -> bytes:
        with self._db.reading() as db:
            item = repo.get_capture(db, inspection_id, capture_id)
        return self._read(next((finding.crop.ref for finding in item.agent_findings
                                if finding.subject is subject and finding.crop), None))

    # Inspection lifecycle --------------------------------------------------

    def open_inspection(self, operator: str, training_case: str = "judging") -> Snapshot:
        now = self._clock()
        item = Inspection(uuid.uuid4().hex[:12], training_case, Stage.AWAITING_TAG, operator, now, now, None, 0)
        with self._db.transaction() as db:
            repo.insert_inspection(db, item, self._rule)
            repo.append_event(db, item, "inspection_opened", "Training inspection opened.", now,
                              None, Stage.AWAITING_TAG)
            self._refresh(db, item.id, now)
            return self._snapshot(db, item.id)

    def close(self, inspection_id: str) -> Snapshot:
        with self._db.transaction() as db:
            now, item = self._clock(), repo.get_inspection(db, inspection_id)
            target = next_stage(item.stage, Command.CLOSE)
            repo.append_event(db, replace(item, stage=target, active_capture_id=None), "inspection_closed",
                              "Inspection closed by the inspector.", now, item.stage, target)
            return self._snapshot(db, inspection_id)

    # Captures --------------------------------------------------------------

    def capture(self, inspection_id: str, kind: CaptureKind, data: bytes, source: CaptureSource,
                facts: PhotoFacts = PhotoFacts()) -> Snapshot:
        with self._db.reading() as db:
            self._require_capture(repo.get_inspection(db, inspection_id), kind)
            if len(repo.list_captures(db, inspection_id)) >= MAX_CAPTURES:
                raise WorkflowError(f"This inspection already holds {MAX_CAPTURES} photos. Start a new inspection.")
        try:
            examination = self._examiner.examine(kind, data, facts)
        except CaptureError as error:
            self.note(inspection_id, _unreadable(kind), f"{SOURCE_LABELS[source]}: {error}")
            raise
        capture_id = uuid.uuid4().hex[:16]
        stored = self._store(inspection_id, capture_id, data, examination)
        try:
            with self._db.transaction() as db:
                snapshot, discard = self._record(db, inspection_id, kind, source, capture_id, examination, stored)
        except NoAnswer:
            raise  # the record may be there all the same, and then it needs its photos
        except BaseException:
            self._discard(stored.refs)
            raise
        self._discard(discard)
        return snapshot

    def confirm(self, inspection_id: str, capture_id: str, corrections: Identifiers | None = None) -> Snapshot:
        with self._db.transaction() as db:
            now, item = self._clock(), repo.get_inspection(db, inspection_id)
            candidate = self._active(db, item, capture_id)
            before = self._confirmed_kinds(db, inspection_id)
            gives_tag = CaptureKind.TAG not in before and _shows_its_tag(candidate)
            if corrections and candidate.kind is CaptureKind.PART and not gives_tag:
                raise CorrectionError("There is nothing to correct in a part photo. Confirm it or retake it.")
            confirmed = merge_corrections(candidate.raw, corrections)
            photo = replace(candidate, status=CaptureStatus.CONFIRMED, confirmed=confirmed, confirmed_at=now)
            detail = f"{CONFIRMED[candidate.kind]} confirmed by the inspector"
            if gives_tag:
                photo, tag = _with_its_tag(photo)
                repo.insert_capture(db, tag)
                detail += ", with the tag beside the part"
            repo.update_capture(db, photo)
            changed = [name for name in ("part", "serial")
                       if getattr(confirmed, name) != getattr(candidate.raw, name)]
            detail += f". Corrected: {', '.join(changed)}." if changed else "."
            target = next_stage(item.stage, Command.CONFIRM, candidate.kind,
                                {*before, candidate.kind, *([CaptureKind.TAG] if gives_tag else [])})
            repo.append_event(db, replace(item, stage=target, active_capture_id=None), "capture_confirmed",
                              detail, now, item.stage, target)
            self._refresh(db, inspection_id, now)
            return self._snapshot(db, inspection_id)

    def retake(self, inspection_id: str, capture_id: str) -> Snapshot:
        with self._db.transaction() as db:
            now, item = self._clock(), repo.get_inspection(db, inspection_id)
            candidate = self._active(db, item, capture_id)
            target = next_stage(item.stage, Command.RETAKE, candidate.kind,
                                self._confirmed_kinds(db, inspection_id))
            repo.reject_capture(db, candidate)
            repo.append_event(db, replace(item, stage=target, active_capture_id=None), "capture_retaken",
                              f"{REJECTED[candidate.kind]} rejected. Retake requested.", now,
                              item.stage, target)
            self._refresh(db, inspection_id, now)
            snapshot = self._snapshot(db, inspection_id)
        self._discard(candidate.crop_refs)
        return snapshot

    # Notes (never change the inspection stage) -----------------------------

    def note(self, inspection_id: str, kind: str, detail: str) -> None:
        with self._db.transaction() as db:
            repo.append_event(db, repo.get_inspection(db, inspection_id), kind, detail, self._clock())

    # Internals -------------------------------------------------------------

    def _snapshot(self, db: Connection, inspection_id: str) -> Snapshot:
        item = repo.get_inspection(db, inspection_id)
        rule, captures = repo.get_rule(db, inspection_id), repo.list_captures(db, inspection_id)
        findings = repo.list_findings(db, inspection_id)
        partial = Snapshot(item, rule, captures, findings, repo.list_events(db, inspection_id),
                           review_status(findings), None, None)
        tag, certificate = partial.confirmed(CaptureKind.TAG), partial.confirmed(CaptureKind.CERTIFICATE)
        seen_before, pending = recall(db, item, tag), partial.pending()
        judgement = judge(tag, certificate, rule, partial.confirmed(CaptureKind.PART), seen_before)
        return replace(partial, issuer_draft=issuer_request_draft(certificate, rule), judgement=judgement,
                       seen_before=seen_before, hints=reflect(pending, lessons(db)) if pending else (),
                       plan=make_plan(self._situation(partial, judgement)))

    def _situation(self, now: Snapshot, judgement: Judgement | None) -> Situation:
        tag, certificate, part = (now.confirmed(kind) for kind in
                                  (CaptureKind.TAG, CaptureKind.CERTIFICATE, CaptureKind.PART))
        tries = {kind: count_tries([photo for photo in now.captures if photo.kind is kind],
                                   _count_unreadable(now, kind)) for kind in CaptureKind}
        return Situation(now.inspection.stage, tag, certificate, part, judgement, tries,
                         is_in_notice=any(finding.result is Result.IN_SCOPE for finding in now.findings),
                         reads_part_photos=self.reads_part_photos)

    def _refresh(self, db: Connection, inspection_id: str, now: float) -> None:
        captures = repo.list_captures(db, inspection_id)

        def latest(kind: CaptureKind, statuses: set[CaptureStatus]) -> Capture | None:
            matches = [c for c in captures if c.kind is kind and c.status in statuses]
            return matches[-1] if matches else None

        confirmed = {CaptureStatus.CONFIRMED}
        findings = evaluate(latest(CaptureKind.TAG, confirmed), latest(CaptureKind.CERTIFICATE, confirmed),
                            latest(CaptureKind.CERTIFICATE, {CaptureStatus.CONFIRMED, CaptureStatus.PENDING,
                                                             CaptureStatus.UNUSABLE}),
                            repo.get_rule(db, inspection_id))
        repo.replace_findings(db, inspection_id, findings, now)

    @staticmethod
    def _require_capture(item: Inspection, kind: CaptureKind) -> None:
        if not can_capture(item.stage, kind):
            raise WorkflowError(f"A {kind} capture is not expected while the inspection is {item.stage}.")

    @staticmethod
    def _confirmed_kinds(db: Connection, inspection_id: str) -> set[CaptureKind]:
        return {photo.kind for photo in repo.list_captures(db, inspection_id)
                if photo.status is CaptureStatus.CONFIRMED}

    @staticmethod
    def _active(db: Connection, item: Inspection, capture_id: str) -> Capture:
        if item.active_capture_id != capture_id:
            raise StaleCapture("That capture is no longer the active candidate. Reload and review the latest one.")
        candidate = repo.get_capture(db, item.id, capture_id)
        if candidate.status is not CaptureStatus.PENDING:
            raise StaleCapture("That capture was already resolved.")
        return candidate

    def _read(self, ref: str | None) -> bytes:
        if ref is None:
            raise NotFound("Evidence was not retained for this capture.")
        try:
            return self._evidence.read(ref)
        except EvidenceError as error:
            raise NotFound("Evidence file is not available.") from error

    def _store(self, inspection_id: str, capture_id: str, data: bytes, examination: Examination) -> _Evidence:
        original, main = f"original.{image_type(data)}", examination.crop_png

        def name(finding: AgentFinding) -> str:  # a finding that shows the photo's main crop shares its file
            return CROP_NAME if finding.crop.png == main else f"{finding.subject}.png"

        crops = {name(finding): finding.crop.png for finding in examination.findings if finding.crop}
        stored = self._evidence.save_all(inspection_id, capture_id, {
            original: data, **({CROP_NAME: main} if main else {}), **crops})

        def filed(finding: AgentFinding) -> AgentFinding:
            if finding.crop is None:
                return finding
            return replace(finding, crop=EvidenceCrop(finding.crop.sha256, ref=stored[name(finding)].ref))

        return _Evidence(stored[original], stored.get(CROP_NAME), tuple(map(filed, examination.findings)),
                         frozenset(item.ref for item in stored.values()))

    def _record(self, db: Connection, inspection_id: str, kind: CaptureKind, source: CaptureSource,
                capture_id: str, examination: Examination,
                stored: _Evidence) -> tuple[Snapshot, frozenset[str]]:
        now, item = self._clock(), repo.get_inspection(db, inspection_id)
        self._require_capture(item, kind)
        usable, crop = examination.visibility is not Visibility.RETAKE, stored.crop
        repo.insert_capture(db, Capture(
            capture_id, inspection_id, kind, source, CaptureStatus.PENDING if usable else CaptureStatus.UNUSABLE,
            now, examination.identifiers, None, None, examination.visibility, examination.reason,
            examination.observations, stored.original.sha256, crop.sha256 if crop else None, stored.original.ref,
            crop.ref if crop else None))
        repo.insert_agent_findings(db, capture_id, stored.findings)
        label, discard = SOURCE_LABELS[source], frozenset()
        if not usable:
            repo.append_event(db, item, "capture_unusable", f"{label}: {examination.reason}", now)
        else:
            if item.active_capture_id:
                previous = repo.get_capture(db, inspection_id, item.active_capture_id)
                repo.reject_capture(db, previous)
                item = repo.append_event(db, item, "capture_superseded",
                                         "A newer capture replaced the unconfirmed candidate.", now)
                discard = previous.crop_refs
            target = next_stage(item.stage, Command.CAPTURE, kind)
            ids = examination.identifiers
            detail = (f"{label}: tag reads part {ids.part}, serial {ids.serial}. Awaiting confirmation."
                      if kind is CaptureKind.TAG else f"{label}: {examination.reason} Awaiting confirmation.")
            repo.append_event(db, replace(item, stage=target, active_capture_id=capture_id), "capture_recorded",
                              detail, now, item.stage, target)
        self._refresh(db, inspection_id, now)
        return self._snapshot(db, inspection_id), discard

    def _discard(self, refs: Collection[str]) -> None:
        """Delete photos and crops that no record refers to. A failure must not hide what happened before."""
        if not refs:
            return
        try:
            self._evidence.delete_all(refs)
        except (EvidenceError, StorageUnavailable) as error:
            log.warning("Could not delete evidence %s (%s).", ", ".join(sorted(refs)), type(error).__name__)
