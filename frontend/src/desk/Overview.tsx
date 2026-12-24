// Where the inspection is, what was found, and what happened so far.
import type { Inspection } from "../backends/types";
import { label, STEP_OF_STAGE, tone } from "./words";

const STEPS = ["Tag", "Certificate", "Review"];
const CHECKS = [
  ["identifier_agreement", "Part and serial"], ["issuer_template", "Issuer template"], ["faa_notice_scope", "FAA notice scope"],
] as const;

export function Progress({ inspection }: { inspection: Inspection }) {
  const current = STEP_OF_STAGE[inspection.stage];
  return (
    <ol className="stepper" id="steps" aria-label="Inspection progress">
      {STEPS.map((name, step) => (
        <li key={name} data-done={step < current || undefined} aria-current={step === current ? "step" : undefined}><b>{name}</b></li>
      ))}
    </ol>
  );
}

/** The state of the case in one look. */
export function Summary({ inspection: { id, stage, findings, review_status: status } }: { inspection: Inspection }) {
  const resultOf = (check: string) => findings.find((finding) => finding.check === check)?.result ?? "awaiting_evidence";
  return (
    <section className="summary" aria-labelledby="review">
      <div className="verdict">
        <p className="eyebrow">{`Case ${id}`}</p>
        <h2 id="review" tabIndex={-1} aria-describedby="stage">{label(status)}</h2>
        <p className="sub" id="stage">{label(stage)}</p>
      </div>
      <dl className="findings">
        {CHECKS.map(([check, name]) => (
          <div key={check}>
            <dt>{name}</dt>
            <dd><span className="tone" id={`f-${check}`} data-tone={tone(resultOf(check))}>{label(resultOf(check))}</span></dd>
          </div>
        ))}
      </dl>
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
