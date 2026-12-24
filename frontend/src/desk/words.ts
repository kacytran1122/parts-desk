// The words and the tones that the worksheet uses for the server's answers.
import type { Stage } from "../backends/types";

const NOTHING_YET = "Not captured";
const LABELS: Record<string, string> = {
  awaiting_evidence: "Awaiting evidence", match: "IDs match", different_values: "Different values",
  insufficient_evidence: "Insufficient evidence", section_present: "Section present",
  issuer_verification_needed: "Issuer verification needed", human_review: "Human review",
  retake_requested: "Retake requested", part_named_in_notice: "Part named in notice",
  part_not_named_in_notice: "Part not named in notice", retake_or_verify: "Retake or verify",
  inspector_review_needed: "Inspector review needed", checks_recorded: "Checks recorded",
  awaiting_tag: "Awaiting tag", confirming_tag: "Confirm the tag reading",
  awaiting_certificate: "Awaiting certificate", confirming_certificate: "Confirm the certificate reading",
  review_ready: "Ready for inspector review", confirming_part: "Confirm the part photo", closed: "Closed",
  training_fixture: "Training fixture", inspector_upload: "Inspector upload",
};
const WARN = new Set(["different_values", "insufficient_evidence", "issuer_verification_needed", "human_review",
  "retake_requested", "inspector_review_needed", "retake_or_verify"]);
const GOOD = new Set(["match", "section_present"]);
const NOTABLE = new Set(["part_named_in_notice"]);
const SUBJECTS: Record<string, string> = {
  part_number: "Part number", serial_number: "Serial number", part: "The part", other_parts: "More parts",
  data_plate: "Data plate", part_tag: "Tag beside it", unread_codes: "Unread codes", size: "Rough size",
};

export const label = (value: string | null | undefined): string => (value ? LABELS[value] ?? value : NOTHING_YET);
export const nameOf = (subject: string): string => SUBJECTS[subject] ?? subject;
export const tone = (value: string): string =>
  WARN.has(value) ? "warn" : GOOD.has(value) ? "good" : NOTABLE.has(value) ? "info" : "wait";

// What each stage is good for. The server decides what is allowed; this only guides the eye.
export const STEP_OF_STAGE: Record<Stage, number> = {
  awaiting_tag: 0, confirming_tag: 0, awaiting_certificate: 1, confirming_certificate: 1, review_ready: 2, confirming_part: 2, closed: 3,
};
export const takesTag = (stage: Stage): boolean => STEP_OF_STAGE[stage] === 0;
export const takesCertificate = (stage: Stage): boolean => STEP_OF_STAGE[stage] === 1 || stage === "review_ready";
export const takesPart = (stage: Stage): boolean => STEP_OF_STAGE[stage] === 2;
