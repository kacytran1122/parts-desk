import { useState } from "react";
import type { Capture, Inspection } from "../backends/types";
import { Action } from "./controls";
import { Evidence } from "./Evidence";
import { CatalogLookup, Specifications } from "./Specifications";
import { Picture } from "./Picture";
import { useSheet } from "./sheet";
import { label, tone } from "./words";

const fields = ["part", "serial"] as const;
const names = { part: "Part number", serial: "Serial number" };
const read = (capture?: Capture | null) => {
  const values = capture?.confirmed ?? capture?.raw;
  return { part: values?.part ?? "", serial: values?.serial ?? "" };
};

export function OutlineReview({ part, standalone = false }: { part: Capture; standalone?: boolean }) {
  const finding = part.agent_findings?.find((item) => item.subject === "part");
  const [title, record] = finding?.source === "CLIP + Smithsonian" ? finding.text : [];
  return (
    <div className="part-preview">
      {finding?.has_crop && <Picture captureId={part.id} subject="part" title="Part outline" description={finding.claim} />}
      <div>{finding?.source === "Visual review" && <span className="family-label">Suggested family</span>}<h3>{finding?.value === "unclassified object" ? "Unknown part" : finding?.value ?? "No outline found"}</h3>
        {title && record?.startsWith("https://n2t.net/ark:/65665/") ? (
          <details className="fold">
            <summary>Similar museum part</summary>
            <a href={record} target="_blank" rel="noreferrer">{title} ↗</a>
            <p className="sub">Visual comparison only. The exact model is unverified.</p>
          </details>
        ) : finding?.source === "Visual review" ? null : <p className="sub">{finding?.has_crop ? "Visual hint only. Check the outline." : "Retake with the part centered."}</p>}
      <Specifications key={part.id} part={part} standalone={standalone} />
      </div>
    </div>
  );
}

/** One comparison for both draft and saved scans. Only the inspector can commit a draft. */
export function Review({ inspection }: { inspection: Inspection }) {
  const sheet = useSheet();
  const { pending, staged, certificate, stage, findings } = inspection;
  const tag = staged?.at(-1) ?? inspection.tag;
  const part = staged?.find((item) => item.kind === "part") ?? inspection.part;
  const paper = pending ?? certificate;
  const [left, setLeft] = useState(read(tag));
  const [right, setRight] = useState(read(paper));
  const complete = fields.every((key) => left[key] && right[key]);
  const matches = fields.every((key) => left[key] === right[key]);
  const agreement = !complete ? "insufficient_evidence" : matches ? "match" : "different_values";
  const issuer = paper?.visibility === "section_missing" ? "issuer_verification_needed" : paper?.visibility;
  const saved = !pending;
  const notice = findings.find((finding) => finding.check === "faa_notice_scope")?.result;
  const attention = agreement !== "match" || issuer !== "section_present";
  const heading = stage === "closed" ? "Inspection closed" : saved ? "Review saved" : "Review scans";
  return (
    <section id={saved ? "review" : "candidate"} className="panel review-sheet" tabIndex={-1} aria-labelledby="review-heading">
      <div className="bar"><h2 id="review-heading">{heading}</h2>
        <span className="tone" data-tone={attention ? "warn" : "good"} role="status">
          {attention ? "Check highlighted items" : "IDs match"}
        </span>
      </div>
      {part && <OutlineReview part={part} />}
      <div className="compare">
        <b>Field</b><b>Tag</b><b>Certificate</b>
        {fields.map((key) => {
          const conflict = !left[key] || left[key] !== right[key];
          return (
            <div className="pair" key={key} data-conflict={conflict || undefined}>
              <span>{names[key]}</span>
              {[left, right].map((values, index) => {
                const source = index ? "Certificate" : "Tag";
                const change = index ? setRight : setLeft;
                return saved ? <strong key={source}>{values[key] || "Unread"}</strong> : (
                  <input key={source} aria-label={source + " " + names[key]} placeholder="Unread" autoComplete="off"
                    maxLength={key === "part" ? 24 : 18} value={values[key]}
                    onChange={(e) => change({ ...values, [key]: e.target.value.toUpperCase() })} />
                );
              })}
            </div>
          );
        })}
      </div>
      {(tag?.raw.description || paper?.raw.description) && (
        <dl className="descriptions">
          {tag?.raw.description && <div><dt>Tag description</dt><dd>{tag.raw.description}</dd></div>}
          {paper?.raw.description && <div><dt>Certificate description</dt><dd>{paper.raw.description}</dd></div>}
        </dl>
      )}
      <CatalogLookup key={left.part + "|" + right.part} initial={left.part === right.part ? left.part : ""} />
      {agreement !== "match" && <p className="attention">{complete ? "Tag and certificate differ." : "Some numbers are missing."}</p>}
      <div className="checkline"><b>Issuer section</b><span className="tone" data-tone={tone(issuer ?? "")}>
        {issuer === "unresolved" ? "Check manually" : label(issuer)}</span></div>
      {saved && notice && <div className="checkline"><b>FAA notice</b><span className="tone" data-tone={tone(notice)}>{label(notice)}</span></div>}
      <details className="fold">
        <summary>Certificate evidence{saved ? " and FAA notice" : ""}</summary>
        <Evidence inspection={inspection} />
      </details>
      <p className="sub">Training only. This review does not approve installation.</p>
      <div className="buttons">
        {pending ? <>
          <Action id="confirm" disabled={fields.some((key) => (!left[key] && !!read(tag)[key]) || (!right[key] && !!read(paper)[key]))}
            onPress={() => sheet.confirmReview(pending.id, left, right)}>Save review</Action>
          <Action id="retake" quiet onPress={() => sheet.retake(pending)}>Retake certificate</Action>
        </> : <>
          <Action id="export" onPress={sheet.exportReport}>Export report</Action>
          {stage !== "closed" && <Action id="close" quiet onPress={sheet.close}>Close inspection</Action>}
        </>}
        <Action id="new" quiet onPress={sheet.startOver}>{saved ? "New inspection" : "Start over"}</Action>
      </div>
    </section>
  );
}
