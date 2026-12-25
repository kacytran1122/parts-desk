// Inspection rules for the public site, where each case lives in the visitor's browser.
//
// They follow workflow.py, rules.py, service.py and report.py. tests/test_public_rules.py replays the
// same inspections through both copies and fails when they disagree. Every function returns a new case.
import type { AgentFinding, Capture, Corrections, HistoryEvent, Inspection, Kind, Rule, Stage, Values } from "./types";

export type Source = "training_fixture" | "inspector_upload";
type Visibility = "section_present" | "section_missing" | "unresolved" | "retake";

/** What was found in a photo of the part. `crop` is the picture of it, in base64. */
interface StoredFinding extends Omit<AgentFinding, "has_crop"> {
  crop: string | null;
}

/** What was read from one photo. `crop` is its evidence picture, in base64. */
export interface Reading extends Values {
  visibility: Visibility | null;
  reason: string;
  observations: string[];
  original_sha256: string;
  crop_sha256: string | null;
  crop: string | null;
  /** Only a photo of the part has some. */
  findings?: StoredFinding[];
}

export interface StoredCapture extends Omit<Reading, keyof Values> {
  id: string;
  kind: Kind;
  source: Source;
  status: "pending" | "confirmed" | "rejected" | "unusable";
  captured_at: number;
  raw: Values;
  confirmed: Values | null;
  confirmed_at: number | null;
}

export interface StoredCase {
  id: string;
  stage: Stage;
  created_at: number;
  updated_at: number;
  active: string | null;
  staged?: string[];
  captures: StoredCapture[];
  events: HistoryEvent[];
}

/** The answer of /api/analyze. */
interface Analysis {
  part: string | null;
  serial: string | null;
  digest: string;
  description?: string | null;
  status?: string;
  reason?: string;
  observations?: { text: string; confidence: number }[];
  footer?: string | null;
  findings?: (StoredFinding & { crop_sha256: string | null })[];
}

interface Finding {
  check: string;
  result: string;
  capture_ids: string[];
  values: object;
  rule: string | null;
}

export const RULE = {
  id: "PD-GE-FOOTER",
  version: 1,
  notice_id: "2023-AAE-EHL-20230801-713",
  source_url: "https://www.faa.gov/aircraft/safety/programs/sups/upn/2023-AAE-EHL-20230801-713",
  scope: "GE bushing 1856M94P01 sold by AOG Technics to TAP Maintenance & Engineering. "
    + "Falsified paperwork characteristics include missing User/Installer Responsibilities language.",
  predicates: {
    part_number: "1856M94P01",
    expected_section: "User/Installer Responsibilities",
    notice_supplier: "AOG Technics",
    notice_buyer: "TAP Maintenance & Engineering",
  },
} as const satisfies Rule & Record<string, unknown>;
const RULE_REF = `${RULE.id}@${RULE.version}`;

const WAITS_IN: Record<Kind, Stage> = { tag: "confirming_tag", certificate: "confirming_certificate", part: "confirming_part" };
/** The photos that each stage takes. The first one shows the part with its tag beside it, or the tag alone. */
const TAKES: Record<Stage, readonly Kind[]> = {
  awaiting_tag: ["part", "tag"], confirming_tag: ["tag"], awaiting_certificate: ["certificate"], confirming_certificate: ["certificate"],
  review_ready: ["certificate", "part"], confirming_part: ["part"], closed: [],
};
// "Part confirmed" would read like an approval. The inspector confirms a photo, never the part.
const CONFIRMED: Record<Kind, string> = { tag: "Tag", certificate: "Certificate", part: "Part photo" };
const REJECTED: Record<Kind, string> = { tag: "Tag reading", certificate: "Certificate reading", part: "Part photo" };
const TEMPLATE_RESULTS: Record<Visibility, string> = {
  section_present: "section_present", section_missing: "issuer_verification_needed",
  unresolved: "human_review", retake: "retake_requested",
};
const NEEDS_REVIEW = ["different_values", "issuer_verification_needed", "human_review"];
const NEEDS_RETAKE = ["retake_requested", "insufficient_evidence"];
const SOURCES: Record<Source, string> = { training_fixture: "Training fixture", inspector_upload: "Inspector upload" };
const VALID = { part: /^[A-Z0-9-]{1,24}$/, serial: /^[A-Z0-9]{1,18}$/ };
const IDENTIFIERS = ["part", "serial"] as const;
const VISIBILITY: Record<string, Visibility> = {
  present: "section_present", missing: "section_missing", unresolved: "unresolved", retake: "retake",
};
const MIN_CONFIDENCE = 0.75; // text the reader is less sure of is not shown, as in vision/ocr.py
const MAX_CAPTURES = 40;

const seconds = () => Date.now() / 1000;
const newId = () => crypto.randomUUID().replaceAll("-", "").slice(0, 12);
const latest = (item: StoredCase, kind: Kind, ...statuses: StoredCapture["status"][]) =>
  item.captures.findLast((capture) => capture.kind === kind && statuses.includes(capture.status)) ?? null;

/** Add a history entry. Without a new stage it is only a note. */
function addEvent(item: StoredCase, type: string, detail: string, stage: Stage | null = null): StoredCase {
  const now = seconds();
  const event = { seq: item.events.length + 1, at: now, type, from_stage: stage && item.stage, to_stage: stage, detail };
  return { ...item, stage: stage ?? item.stage, updated_at: now, events: [...item.events, event] };
}

function updateCapture(item: StoredCase, id: string, changes: Partial<StoredCapture>): StoredCase {
  return { ...item, captures: item.captures.map((capture) => (capture.id === id ? { ...capture, ...changes } : capture)) };
}

/** The reading stays in the record, but its pictures go. */
function reject(item: StoredCase, id: string): StoredCase {
  const findings = item.captures.find((capture) => capture.id === id)?.findings?.map((finding) => ({ ...finding, crop: null }));
  return updateCapture(item, id, { status: "rejected", crop: null, ...(findings && { findings }) });
}

function activeCapture(item: StoredCase, captureId: string): StoredCapture {
  const found = item.captures.find((capture) => capture.id === captureId);
  if (!found || item.active !== captureId) {
    throw new Error("That capture is no longer the active candidate. Reload and review the latest one.");
  }
  return found;
}

/** Where the inspection goes on once nothing waits: at the paper that is still missing. */
function missingPaper(item: StoredCase): Stage {
  if (!latest(item, "tag", "confirmed")) return "awaiting_tag";
  return latest(item, "certificate", "confirmed") ? "review_ready" : "awaiting_certificate";
}

export function openCase(): StoredCase {
  const now = seconds();
  const opened: HistoryEvent = {
    seq: 1, at: now, type: "inspection_opened", from_stage: null, to_stage: "awaiting_tag", detail: "Training inspection opened.",
  };
  return { id: newId(), stage: "awaiting_tag", created_at: now, updated_at: now, active: null, captures: [], events: [opened] };
}

/** Refuse a photo the current stage cannot use. Call it before the slow analysis too. */
export function requireCapture(item: StoredCase, kind: Kind): Stage {
  if (!TAKES[item.stage].includes(kind)) throw new Error(`A ${kind} capture is not expected while the inspection is ${item.stage}.`);
  if (item.captures.length >= MAX_CAPTURES) {
    throw new Error(`This inspection already holds ${MAX_CAPTURES} photos. Start a new inspection.`);
  }
  return WAITS_IN[kind];
}

/** Turn the answer of /api/analyze into a reading for `record`. */
export function readingFrom({
  part, serial, description, status = "", reason, observations = [], digest, footer, findings,
}: Analysis): Reading {
  const partItself = findings?.find(({ subject }) => subject === "part");
  return {
    part, serial, description: description ?? null, visibility: VISIBILITY[status] ?? null,
    reason: reason ?? "Training QR decoded.",
    observations: observations.filter((line) => line.confidence >= MIN_CONFIDENCE).map((line) => line.text),
    original_sha256: digest, crop: footer ?? partItself?.crop ?? null, crop_sha256: partItself?.crop_sha256 ?? null,
    ...(findings && { findings }),
  };
}

export function record(item: StoredCase, photo: Reading & { kind: Kind; source: Source }): StoredCase {
  const { part, serial, description, ...rest } = photo;
  const stage = requireCapture(item, photo.kind);
  const usable = photo.visibility !== "retake";
  const capture: StoredCapture = {
    ...rest, id: newId(), status: usable ? "pending" : "unusable", captured_at: seconds(),
    raw: { part, serial, description }, confirmed: null, confirmed_at: null,
  };
  const label = SOURCES[photo.source];
  if (!usable) {
    return addEvent({ ...item, captures: [...item.captures, capture] }, "capture_unusable", `${label}: ${photo.reason}`);
  }
  const ready = item.active
    ? addEvent(reject(item, item.active), "capture_superseded", "A newer capture replaced the unconfirmed candidate.")
    : item;
  const detail = photo.kind === "tag" ? `tag reads part ${part}, serial ${serial}.` : photo.reason;
  return addEvent({ ...ready, active: capture.id, captures: [...ready.captures, capture] }, "capture_recorded",
    `${label}: ${detail} Awaiting confirmation.`, stage);
}

export function recordUnreadable(item: StoredCase, kind: Kind, source: Source, message: string): StoredCase {
  return addEvent(item, `${kind}_unreadable`, `${SOURCES[source]}: ${message}`);
}

function corrected(name: "part" | "serial", value: string | null | undefined, read: string | null): string | null {
  if (!value) return read;
  const cleaned = value.trim().toUpperCase();
  if (!VALID[name].test(cleaned)) throw new Error("Corrections may contain only letters, digits, and dashes.");
  return cleaned;
}

/** A confirmed photo of the part, and the tag in it as a reading of its own. Corrections are about the tag. */
function withItsTag(photo: StoredCapture): StoredCapture[] {
  const tag = { ...photo, id: newId(), kind: "tag" as const, reason: "Read from the photo of the part.", crop: null, crop_sha256: null, findings: [] };
  return [{ ...photo, confirmed: photo.raw }, tag];
}

export function confirm(item: StoredCase, captureId: string, corrections: Corrections = {}): StoredCase {
  const waiting = activeCapture(item, captureId);
  const { kind, raw } = waiting;
  const givesTag = kind === "part" && Boolean(raw.part && raw.serial) && !latest(item, "tag", "confirmed");
  if (kind === "part" && !givesTag && (corrections.part || corrections.serial)) {
    throw new Error("There is nothing to correct in a part photo. Confirm it or retake it.");
  }
  const confirmed = { ...raw, part: corrected("part", corrections.part, raw.part), serial: corrected("serial", corrections.serial, raw.serial) };
  const photo: StoredCapture = { ...waiting, status: "confirmed", confirmed, confirmed_at: seconds() };
  const captures = item.captures.flatMap((capture) => (capture !== waiting ? capture : givesTag ? withItsTag(photo) : photo));
  const changed = changedFields(raw, confirmed);
  const detail = `${CONFIRMED[kind]} confirmed by the inspector${givesTag ? ", with the tag beside the part" : ""}.`
    + (changed.length ? ` Corrected: ${changed.join(", ")}.` : "");
  const updated = { ...item, captures, active: null };
  return addEvent(updated, "capture_confirmed", detail, missingPaper(updated));
}

/** Keep early scans pending until a single review. No confirmation event is written here. */
export function stageScan(item: StoredCase, captureId: string): StoredCase {
  const scan = activeCapture(item, captureId);
  if (scan.kind === "certificate" || latest(item, "certificate", "confirmed")) return item;
  const staged = item.staged ?? [];
  if (staged.length && scan.kind !== "tag") throw new Error("Scan the tag or start over.");
  const hasTag = scan.kind === "tag" || (scan.raw.part && scan.raw.serial);
  return addEvent({ ...item, active: null, staged: [...staged, scan.id] }, "scan_staged",
    "Saved for review.", hasTag ? "awaiting_certificate" : "awaiting_tag");
}

/** The browser writes the full review in one transaction, or none of it. */
export function confirmReview(item: StoredCase, id: string, tag: Corrections, certificate: Corrections) {
  const final = activeCapture(item, id);
  if (final.kind !== "certificate" || !item.staged?.length) throw new Error("Reload the latest review.");
  let updated: StoredCase = { ...item, staged: undefined };
  for (const scanId of item.staged) {
    const scan = item.captures.find((entry) => entry.id === scanId);
    if (!scan || scan.status !== "pending") throw new Error("Reload the latest review.");
    const hasTag = scan.kind === "tag" || (scan.raw.part && scan.raw.serial);
    updated = confirm({ ...updated, active: scanId }, scanId, hasTag ? tag : {});
  }
  return confirm({ ...updated, active: id }, id, certificate);
}

export function retake(item: StoredCase, captureId: string): StoredCase {
  const { kind } = activeCapture(item, captureId);
  const updated = { ...reject(item, captureId), active: null };
  return addEvent(updated, "capture_retaken", `${REJECTED[kind]} rejected. Retake requested.`, item.staged?.length ? "awaiting_certificate" : missingPaper(updated));
}

export function close(item: StoredCase): StoredCase {
  if (item.stage === "closed") throw new Error("This inspection is closed. Start a new one.");
  return addEvent({ ...item, active: null }, "inspection_closed", "Inspection closed by the inspector.", "closed");
}

const changedFields = (raw: Values, confirmed: Values) => IDENTIFIERS.filter((name) => raw[name] !== confirmed[name]);
const ids = (...captures: (StoredCapture | null)[]) => captures.flatMap((capture) => capture?.id ?? []);
const identifiers = ({ confirmed, raw }: StoredCapture) => {
  const { part, serial } = confirmed ?? raw;
  return { part, serial };
};

function identifierFinding(tag: StoredCapture | null, certificate: StoredCapture | null): Finding {
  const finding = { check: "identifier_agreement", capture_ids: ids(tag, certificate), rule: null };
  if (!tag || !certificate) return { ...finding, result: "awaiting_evidence", values: {} };
  const left = identifiers(tag);
  const right = identifiers(certificate);
  const complete = left.part && left.serial && right.part && right.serial;
  const same = left.part === right.part && left.serial === right.serial;
  return {
    ...finding, result: !complete ? "insufficient_evidence" : same ? "match" : "different_values",
    values: { tag: left, certificate: right },
  };
}

function templateFinding(certificate: StoredCapture | null, attempt: StoredCapture | null): Finding {
  const finding = { check: "issuer_template", capture_ids: [], rule: RULE_REF };
  if (certificate?.visibility) {
    const { visibility, reason } = certificate;
    return { ...finding, result: TEMPLATE_RESULTS[visibility], capture_ids: ids(certificate),
      values: { visibility, reason, expected_section: RULE.predicates.expected_section } };
  }
  if (attempt?.status === "unusable") {
    return { ...finding, result: "retake_requested", capture_ids: ids(attempt), values: { visibility: "retake", reason: attempt.reason } };
  }
  return { ...finding, result: "awaiting_evidence", values: {} };
}

function scopeFinding(tag: StoredCapture | null, certificate: StoredCapture | null): Finding {
  const source = tag ?? certificate;
  const part = source && identifiers(source).part;
  const finding = { check: "faa_notice_scope", capture_ids: ids(source), rule: RULE_REF };
  if (!part) return { ...finding, result: "awaiting_evidence", values: {} };
  const named = part === RULE.predicates.part_number;
  return { ...finding, result: named ? "part_named_in_notice" : "part_not_named_in_notice",
    values: { part, notice_part: RULE.predicates.part_number, supplier_verified: false, buyer_verified: false } };
}

function reviewStatus(identifiersMatch: Finding, template: Finding, scope: Finding): string {
  const results = [identifiersMatch.result, template.result, scope.result];
  if (results.some((result) => NEEDS_REVIEW.includes(result))) return "inspector_review_needed";
  if (results.some((result) => NEEDS_RETAKE.includes(result))) return "retake_or_verify";
  return identifiersMatch.result === "match" && template.result === "section_present" ? "checks_recorded" : "awaiting_evidence";
}

function issuerDraft(certificate: StoredCapture | null): string | null {
  if (certificate?.visibility !== "section_missing") return null;
  const { part, serial } = identifiers(certificate);
  return `Please verify the release record for part ${part || "(unread)"}, serial ${serial || "(unread)"}. `
    + `The expected ${RULE.predicates.expected_section} section is absent from a visible area of the submitted certificate photo. `
    + `Evidence SHA-256: ${certificate.original_sha256}. Reference: FAA notice ${RULE.notice_id} (${RULE.source_url}). `
    + "This is a training exercise draft for inspector review.";
}

function captureView(capture: StoredCapture | null | undefined): (Capture & { corrected_fields: string[] }) | null {
  if (!capture) return null;
  const { crop, findings = [], ...shown } = capture;
  return {
    ...shown, corrected_fields: shown.confirmed ? changedFields(shown.raw, shown.confirmed) : [], has_crop: Boolean(crop),
    agent_findings: findings.map(({ crop: picture, ...finding }) => ({ ...finding, has_crop: Boolean(picture) })),
  };
}

/** Everything the worksheet and the exported report show, in the same shape as the server's answer. */
export function view(item: StoredCase): Inspection {
  const tag = latest(item, "tag", "confirmed");
  const certificate = latest(item, "certificate", "confirmed");
  const attempt = latest(item, "certificate", "pending", "confirmed", "unusable");
  const findings = [identifierFinding(tag, certificate), templateFinding(certificate, attempt), scopeFinding(tag, certificate)] as const;
  const report = {
    id: item.id, mode: "drill", stage: item.stage, created_at: item.created_at, updated_at: item.updated_at,
    review_status: reviewStatus(...findings),
    ...(item.staged?.length && { staged: item.staged.map((id) => captureView(item.captures.find((c) => c.id === id))!) }),
    pending: captureView(item.captures.find((capture) => capture.id === item.active)),
    tag: captureView(tag), certificate: captureView(certificate), part: captureView(latest(item, "part", "confirmed")),
    latest_certificate_attempt: captureView(attempt),
    findings: [...findings], rule: RULE, issuer_draft: issuerDraft(certificate),
    human_determination: "An inspector determines installation eligibility. This report approves nothing.",
    last_seq: item.events.length, events: item.events,
  };
  return report;
}
