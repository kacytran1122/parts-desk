// Where the inspection is, what was found, and what happened so far.
import type { Inspection } from "../backends/types";
import { Action } from "./controls";
import { WholePlan } from "./Plan";
import { useSheet, useSheetState } from "./sheet";
import { label, STEP_OF_STAGE, tone } from "./words";
import { nextTask } from "./worksheet";

const CHECKS = [
  ["identifier_agreement", "Part and serial"], ["issuer_template", "Issuer template"], ["faa_notice_scope", "FAA notice scope"],
] as const;

export function Progress({ inspection }: { inspection: Inspection | null }) {
  const { noPartPhotos, extra } = useSheetState();
  const sheet = useSheet();
  if (inspection?.stage === "awaiting_tag" && inspection.staged?.length && extra !== "tag") return null;
  const reviewing = sheet.quick && inspection?.pending?.kind === "certificate";
  const steps = [noPartPhotos || (sheet.quick && inspection?.stage === "awaiting_tag" && inspection.staged?.length) ? "Tag" : "Part", "Certificate", "Review"];
  // A photo of the part begins the inspection. After both papers, it belongs to the review.
  const isFirstScan = inspection?.stage === "confirming_part" && !inspection.certificate;
  const current = reviewing ? 2 : isFirstScan ? 0 : STEP_OF_STAGE[inspection?.stage ?? "awaiting_tag"];
  return (
    <ol className="stepper" id="steps" aria-label="Inspection progress">
      {steps.map((name, step) => (
        <li key={name} data-done={step < current || undefined} aria-current={step === current ? "step" : undefined}><b>{name}</b></li>
      ))}
    </ol>
  );
}

/** The state of the case in one look, and what the inspector can do with it. */
export function Summary({ inspection: { id, stage, findings, plan, review_status: status } }: { inspection: Inspection }) {
  const sheet = useSheet();
  const { earlier } = useSheetState();
  const next = nextTask(plan);
  const photo = stage === "review_ready" ? next?.photo : null; // before that, the camera is open anyway
  const resultOf = (check: string) => findings.find((finding) => finding.check === check)?.result ?? "awaiting_evidence";
  return (
    <section className="summary" aria-labelledby="review">
      <div className="verdict">
        <p className="eyebrow">{`Case ${id}`}</p>
        <h2 id="review" tabIndex={-1} aria-describedby="stage">{label(status)}</h2>
        <p className="sub" id="stage">{next ? <><b>{`Next: ${next.title}.`}</b> {next.reason}</> : label(stage)}</p>
      </div>
      <dl className="findings">
        {CHECKS.map(([check, name]) => (
          <div key={check}>
            <dt>{name}</dt>
            <dd><span className="tone" id={`f-${check}`} data-tone={tone(resultOf(check))}>{label(resultOf(check))}</span></dd>
          </div>
        ))}
      </dl>
      {plan && <WholePlan plan={plan} />}
      <div className="buttons">
        {photo && <Action id="next" onPress={() => sheet.photograph(photo)}>Open the camera</Action>}
        {earlier && <Action id="earlier" quiet onPress={sheet.openEarlier}>{`Back to case ${earlier.id}`}</Action>}
        <Action id="new" quiet={Boolean(photo)} onPress={sheet.startOver}>New inspection</Action>
        <Action id="export" quiet onPress={sheet.exportReport}>Export evidence report</Action>
        <Action id="close" quiet disabled={stage === "closed"} onPress={sheet.close}>Close inspection</Action>
      </div>
    </section>
  );
}

export function History({ inspection: { events, last_seq: last } }: { inspection: Inspection }) {
  return (
    <section className="panel timeline" aria-labelledby="history-title">
      <div className="bar"><h2 id="history-title">Inspection history</h2><span className="sub">{`Event ${last}`}</span></div>
      <ol id="events">
        {events.toReversed().map((event) => (
          <li key={event.seq}>{`#${event.seq} ${event.detail}${event.to_stage ? ` → ${label(event.to_stage)}` : ""}`}</li>
        ))}
      </ol>
    </section>
  );
}
