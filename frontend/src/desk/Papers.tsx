// The two confirmed papers of an inspection: the part's tag and its release certificate.
import type { Capture, Inspection } from "../backends/types";
import { Action } from "./controls";
import { useSheet } from "./sheet";
import { label } from "./words";

export const sourceOf = (capture: Capture | null | undefined, otherwise = "") =>
  capture ? `${label(capture.source)} · confirmed` : otherwise;

function Value({ name, value }: { name: string; value: string | null | undefined }) {
  return <div><dt>{name}</dt><dd data-empty={value ? undefined : true}>{value ?? label(null)}</dd></div>;
}

function Numbers({ paper: { confirmed } }: { paper: Capture }) {
  return (
    <dl className="fields">
      <Value name="Part number" value={confirmed?.part} />
      <Value name="Serial number" value={confirmed?.serial} />
    </dl>
  );
}

export function TagCard({ tag }: { tag: Capture }) {
  return (
    <section className="panel tag-card" aria-labelledby="tag-title">
      <div className="bar"><h2 id="tag-title">Part tag</h2><span className="sub">{sourceOf(tag)}</span></div>
      <Numbers paper={tag} />
    </section>
  );
}

export function CertificateCard({ certificate, stage }: { certificate: Capture; stage: Inspection["stage"] }) {
  const sheet = useSheet();
  const description = certificate.confirmed?.description;
  return (
    <section className="panel paper-card" aria-labelledby="cert-title">
      <div className="bar"><h2 id="cert-title">Certificate</h2><span className="sub">{sourceOf(certificate)}</span></div>
      <Numbers paper={certificate} />
      {description && <p className="sub">Block 7: {description}</p>}
      {stage === "review_ready" && (
        <div className="buttons">
          <Action id="scan-certificate" quiet onPress={() => sheet.photograph("certificate")}>Scan the certificate again</Action>
        </div>
      )}
    </section>
  );
}
