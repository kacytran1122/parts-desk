"""Row mapping and queries. Every function runs inside a caller-owned transaction."""
from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import replace

from partsdesk.agents.finding import Agent, AgentFinding, EvidenceCrop, Subject
from partsdesk.domain import (Capture, CaptureKind, CaptureSource, CaptureStatus, Check, Event, Finding,
                              Identifiers, Inspection, Result, RuleRevision, Stage, Visibility, frozen_map)
from partsdesk.storage.database import Connection, Row


class NotFound(LookupError):
    pass


def _optional(enum: type, value: str | None):  # noqa: ANN202 - small enum helper
    return enum(value) if value is not None else None


def _inspection(row: Row) -> Inspection:
    return Inspection(row["id"], row["training_case"], Stage(row["stage"]), row["operator"], row["created_at"],
                      row["updated_at"], row["active_capture_id"], row["last_seq"])


def _agent_finding(row: Row) -> AgentFinding:
    crop = EvidenceCrop(row["crop_sha256"], ref=row["crop_ref"]) if row["crop_sha256"] else None
    return AgentFinding(Agent(row["agent"]), Subject(row["subject"]), row["claim"], row["source"], row["value"],
                        row["confidence"], crop, tuple(json.loads(row["lines"])))


def _capture(row: Row, agent_findings: tuple[AgentFinding, ...]) -> Capture:
    return Capture(
        id=row["id"], inspection_id=row["inspection_id"], kind=CaptureKind(row["kind"]),
        source=CaptureSource(row["source"]), status=CaptureStatus(row["status"]), captured_at=row["captured_at"],
        raw=Identifiers.from_dict(json.loads(row["raw"])),
        confirmed=Identifiers.from_dict(json.loads(row["confirmed"]) if row["confirmed"] else None),
        confirmed_at=row["confirmed_at"], visibility=_optional(Visibility, row["visibility"]),
        reason=row["reason"], observations=tuple(json.loads(row["observations"])),
        original_sha256=row["original_sha256"], crop_sha256=row["crop_sha256"],
        original_ref=row["original_ref"], crop_ref=row["crop_ref"], agent_findings=agent_findings,
    )


def add_rule(db: Connection, rule: RuleRevision) -> None:
    """A stored version of a rule never changes. Writes nothing then, which also works when only reading is allowed."""
    if db.execute("SELECT id FROM rule_revisions WHERE id=? AND version=?", (rule.id, rule.version)).fetchone():
        return
    db.execute("INSERT INTO rule_revisions(id, version, notice_id, source_url, scope, predicates) VALUES(?,?,?,?,?,?)",
               (rule.id, rule.version, rule.notice_id, rule.source_url, rule.scope,
                json.dumps(dict(rule.predicates), sort_keys=True)))


def insert_inspection(db: Connection, item: Inspection, rule: RuleRevision) -> None:
    db.execute("INSERT INTO inspections(id, training_case, stage, operator, created_at, updated_at, "
               "active_capture_id, last_seq, rule_id, rule_version) VALUES(?,?,?,?,?,?,?,?,?,?)",
               (item.id, item.training_case, item.stage, item.operator, item.created_at, item.updated_at,
                item.active_capture_id, item.last_seq, rule.id, rule.version))


def get_inspection(db: Connection, inspection_id: str) -> Inspection:
    row = db.execute("SELECT * FROM inspections WHERE id=?", (inspection_id,)).fetchone()
    if row is None:
        raise NotFound("Inspection was not found.")
    return _inspection(row)


def update_inspection(db: Connection, item: Inspection) -> None:
    db.execute("UPDATE inspections SET stage=?, updated_at=?, active_capture_id=?, last_seq=? WHERE id=?",
               (item.stage, item.updated_at, item.active_capture_id, item.last_seq, item.id))


def append_event(db: Connection, item: Inspection, kind: str, detail: str, at: float,
                 from_stage: Stage | None = None, to_stage: Stage | None = None) -> Inspection:
    """Record the next monotonic event and return the inspection with its new sequence."""
    updated = replace(item, last_seq=item.last_seq + 1, updated_at=at)
    db.execute("INSERT INTO events VALUES(?,?,?,?,?,?,?)",
               (item.id, updated.last_seq, at, kind, from_stage, to_stage, detail))
    update_inspection(db, updated)
    return updated


def list_events(db: Connection, inspection_id: str, after: int = 0) -> tuple[Event, ...]:
    rows = db.execute("SELECT * FROM events WHERE inspection_id=? AND seq>? ORDER BY seq", (inspection_id, after))
    return tuple(Event(row["inspection_id"], row["seq"], row["at"], row["type"],
                       _optional(Stage, row["from_stage"]), _optional(Stage, row["to_stage"]), row["detail"])
                 for row in rows)


def _capture_params(item: Capture) -> tuple:
    return (item.inspection_id, item.kind, item.source, item.status, item.captured_at,
            json.dumps(item.raw.to_dict()), json.dumps(item.confirmed.to_dict()) if item.confirmed else None,
            item.confirmed_at, item.visibility, item.reason, json.dumps(list(item.observations)),
            item.original_sha256, item.crop_sha256, item.original_ref, item.crop_ref)


def insert_capture(db: Connection, item: Capture) -> None:
    db.execute("INSERT INTO captures(inspection_id, kind, source, status, captured_at, raw, confirmed, "
               "confirmed_at, visibility, reason, observations, original_sha256, crop_sha256, original_ref, "
               "crop_ref, id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (*_capture_params(item), item.id))


def insert_agent_findings(db: Connection, capture_id: str, findings: tuple[AgentFinding, ...]) -> None:
    db.executemany("INSERT INTO agent_findings(capture_id, position, agent, subject, claim, source, value, confidence, "
                   "lines, crop_sha256, crop_ref) VALUES(?,?,?,?,?,?,?,?,?,?,?)", [
        (capture_id, position, item.agent, item.subject, item.claim, item.source, item.value, item.confidence,
         json.dumps(list(item.text)), item.crop.sha256 if item.crop else None, item.crop.ref if item.crop else None)
        for position, item in enumerate(findings)])


def reject_capture(db: Connection, item: Capture) -> None:
    """Keep the record and its hashes, but forget the crops: the caller deletes those files."""
    update_capture(db, replace(item, status=CaptureStatus.REJECTED, crop_ref=None))
    db.execute("UPDATE agent_findings SET crop_ref=NULL WHERE capture_id=?", (item.id,))


def update_capture(db: Connection, item: Capture) -> None:
    db.execute("UPDATE captures SET inspection_id=?, kind=?, source=?, status=?, captured_at=?, raw=?, "
               "confirmed=?, confirmed_at=?, visibility=?, reason=?, observations=?, original_sha256=?, "
               "crop_sha256=?, original_ref=?, crop_ref=? WHERE id=?", (*_capture_params(item), item.id))


def get_capture(db: Connection, inspection_id: str, capture_id: str) -> Capture:
    row = db.execute("SELECT * FROM captures WHERE inspection_id=? AND id=?", (inspection_id, capture_id)).fetchone()
    if row is None:
        raise NotFound("Capture was not found.")
    findings = db.execute("SELECT * FROM agent_findings WHERE capture_id=? ORDER BY position", (capture_id,))
    return _capture(row, tuple(_agent_finding(item) for item in findings))


def list_captures(db: Connection, inspection_id: str) -> tuple[Capture, ...]:
    findings: dict[str, list[AgentFinding]] = defaultdict(list)
    for row in db.execute("SELECT f.* FROM agent_findings f JOIN captures c ON c.id=f.capture_id "
                          "WHERE c.inspection_id=? ORDER BY f.capture_id, f.position", (inspection_id,)):
        findings[row["capture_id"]].append(_agent_finding(row))
    rows = db.execute("SELECT * FROM captures WHERE inspection_id=? ORDER BY rowid", (inspection_id,))
    return tuple(_capture(row, tuple(findings[row["id"]])) for row in rows)


def earlier_inspections(db: Connection, now: Inspection, ids: Identifiers, limit: int) -> tuple[Inspection, ...]:
    """Inspections opened before this one that got as far as a certificate, with these two numbers on a paper."""
    # `confirmed` begins with these two values. They hold only letters, digits and dashes, so none is a wildcard.
    numbers = json.dumps({"part": ids.part, "serial": ids.serial}).removesuffix("}") + ",%"
    rows = db.execute("SELECT i.* FROM inspections i WHERE i.created_at<? "
                      "AND EXISTS(SELECT 1 FROM captures c WHERE c.inspection_id=i.id AND c.status=? AND c.kind=?) "
                      "AND EXISTS(SELECT 1 FROM captures c WHERE c.inspection_id=i.id AND c.status=? AND c.kind<>? "
                      "AND c.confirmed LIKE ?) ORDER BY i.created_at DESC LIMIT ?",
                      (now.created_at, CaptureStatus.CONFIRMED, CaptureKind.CERTIFICATE,
                       CaptureStatus.CONFIRMED, CaptureKind.PART, numbers, limit))
    return tuple(_inspection(row) for row in rows)


def confirmed_readings(db: Connection, kind: CaptureKind, limit: int) -> tuple[tuple[Identifiers, Identifiers], ...]:
    """What was read and what the inspector confirmed, the newest first."""
    rows = db.execute("SELECT raw, confirmed FROM captures WHERE status=? AND kind=? "
                      "ORDER BY confirmed_at DESC LIMIT ?", (CaptureStatus.CONFIRMED, kind, limit))
    return tuple((Identifiers.from_dict(json.loads(row["raw"])), Identifiers.from_dict(json.loads(row["confirmed"])))
                 for row in rows)


def get_rule(db: Connection, inspection_id: str) -> RuleRevision:
    row = db.execute("SELECT r.* FROM rule_revisions r JOIN inspections i ON r.id=i.rule_id AND "
                     "r.version=i.rule_version WHERE i.id=?", (inspection_id,)).fetchone()
    if row is None:
        raise NotFound("Rule revision was not found.")
    return RuleRevision(row["id"], row["version"], row["notice_id"], row["source_url"], row["scope"],
                        frozen_map(json.loads(row["predicates"])))


def replace_findings(db: Connection, inspection_id: str, findings: tuple[Finding, ...], at: float) -> None:
    db.execute("DELETE FROM findings WHERE inspection_id=?", (inspection_id,))
    db.executemany("INSERT INTO findings VALUES(?,?,?,?,?,?,?)", [
        (inspection_id, item.check, item.result, json.dumps(list(item.capture_ids)),
         json.dumps(dict(item.values), sort_keys=True), item.rule, at) for item in findings])


def list_findings(db: Connection, inspection_id: str) -> tuple[Finding, ...]:
    rows = db.execute("SELECT * FROM findings WHERE inspection_id=? ORDER BY check_name", (inspection_id,))
    order = list(Check)
    items = [Finding(Check(row["check_name"]), Result(row["result"]), tuple(json.loads(row["capture_ids"])),
                     frozen_map(json.loads(row["evaluated"])), row["rule"]) for row in rows]
    return tuple(sorted(items, key=lambda item: order.index(item.check)))
