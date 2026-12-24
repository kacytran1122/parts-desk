import type { Capture, Inspection } from "../backends/types";
import { Action } from "./controls";
import { Picture } from "./Picture";
import { useSheet } from "./sheet";

const hashesOf = ({ original_sha256: original, crop_sha256: crop }: Capture) =>
  `Original SHA-256 ${original}${crop ? ` · crop ${crop}` : ""}`;

function ReadText({ attempt }: { attempt: Capture }) {
  return (
    <details className="fold">
      <summary>Read text and image hashes</summary>
      <p className="sub">Text read from the photo is shown as data. It never changes the workflow.</p>
      {/* The same line can be on a paper twice, and the list never changes for one photo. */}
      {/* oxlint-disable-next-line react/no-array-index-key */}
      <ul id="lines">{attempt.observations.map((line, place) => <li key={place}>{line}</li>)}</ul>
      <p className="digest">{hashesOf(attempt)}</p>
    </details>
  );
}

/** What the issuer's section of the certificate shows, and what the inspector can do with it. */
export function Evidence({ inspection }: { inspection: Inspection }) {
  const sheet = useSheet();
  const { latest_certificate_attempt: attempt, issuer_draft: draft, rule } = inspection;
  return (
    <section className="panel evidence" aria-labelledby="evidence-title">
      <div className="bar"><h2 id="evidence-title">Issuer evidence</h2><span className="pill">{`${rule.id}@${rule.version}`}</span></div>
      <p id="evidence-reason">{attempt?.reason ?? "Load a certificate photo to inspect its expected footer."}</p>
      {attempt?.has_crop && (
        <figure id="crop-wrap">
          <div id="crop">
            <Picture captureId={attempt.id} title="Issuer's section"
              description="The area of the certificate where the User/Installer Responsibilities section belongs" />
          </div>
          <figcaption>Expected section area from the submitted photo</figcaption>
        </figure>
      )}
      {attempt && <ReadText attempt={attempt} />}
      {draft && (
        <details className="fold">
          <summary>Draft issuer verification request</summary>
          <p>{draft}</p>
          <p className="sub">For inspector review. Nothing is sent automatically.</p>
        </details>
      )}
      <div className="buttons">
        <Action id="export" quiet onPress={sheet.exportReport}>Export evidence report</Action>
        <Action id="close" quiet disabled={inspection.stage === "closed"} onPress={sheet.close}>Close inspection</Action>
      </div>
      <div className="scope">
        <h3>FAA notice scope</h3>
        <p>{rule.scope}</p>
        <a href={rule.source_url} target="_blank" rel="noopener noreferrer">Open FAA notice</a>
        <p className="sub">An inspector determines installation eligibility. This worksheet approves nothing.</p>
      </div>
    </section>
  );
}
