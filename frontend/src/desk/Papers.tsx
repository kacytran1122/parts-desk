// The two papers of an inspection: the part's tag and its release certificate.
import { useState } from "react";
import type { Capture, Inspection } from "../backends/types";
import { Action, Upload } from "./controls";
import { useSheet } from "./sheet";
import { label, takesCertificate, takesTag } from "./words";

const SAMPLES = [
  ["missing", "Matching serial · section missing"], ["clean", "Matching serial · section present"],
  ["cropped", "Footer cropped"], ["mismatch", "Different serial"], ["adversarial", "Instruction printed on form"],
] as const;

export const sourceOf = (capture: Capture | null | undefined, otherwise = "") =>
  capture ? `${label(capture.source)} · confirmed` : otherwise;

function Value({ name, value }: { name: string; value: string | null | undefined }) {
  return <div><dt>{name}</dt><dd data-empty={value ? undefined : true}>{value ?? label(null)}</dd></div>;
}

function Numbers({ paper }: { paper: Capture | null }) {
  return (
    <dl className="fields">
      <Value name="Part number" value={paper?.confirmed?.part} />
      <Value name="Serial number" value={paper?.confirmed?.serial} />
    </dl>
  );
}

export function TagCard({ inspection: { tag, stage } }: { inspection: Inspection }) {
  const sheet = useSheet();
  return (
    <section className="panel tag-card" aria-labelledby="tag-title">
      <div className="bar"><h2 id="tag-title" tabIndex={-1}>Part tag</h2><span className="sub">{sourceOf(tag)}</span></div>
      <Numbers paper={tag} />
      {/* Hidden, not taken away: a photo may still be on its way from the camera when another tab goes on. */}
      <div className="buttons" hidden={!takesTag(stage)}>
        <Action id="tag" onPress={() => sheet.takeSample("tag", "tag")}>Read training QR</Action>
        <Upload id="tag-upload" kind="tag">Upload tag photo</Upload>
      </div>
    </section>
  );
}

export function CertificateCard({ inspection: { certificate, stage } }: { inspection: Inspection }) {
  const sheet = useSheet();
  const [sample, setSample] = useState<string>(SAMPLES[0][0]);
  const isClosed = !takesCertificate(stage);
  const description = certificate?.confirmed?.description;
  return (
    <section className="panel paper-card" aria-labelledby="cert-title" data-done={certificate ? true : undefined}>
      <div className="bar"><h2 id="cert-title" tabIndex={-1}>Certificate photo</h2><span className="sub">{sourceOf(certificate)}</span></div>
      <Numbers paper={certificate} />
      {description && <p className="sub">Block 7: {description}</p>}
      {takesTag(stage) && <p className="sub">Confirm the tag first. Then this card opens up.</p>}
      <div>
        <label htmlFor="variant">Training photo</label>
        <select id="variant" disabled={isClosed} value={sample} onChange={(event) => setSample(event.target.value)}>
          {SAMPLES.map(([name, title]) => <option key={name} value={name}>{title}</option>)}
        </select>
      </div>
      <div className="buttons">
        <Action id="fixture" disabled={isClosed} onPress={() => sheet.takeSample("fixture", sample)}>Analyze photo</Action>
        <Upload id="cert-upload" kind="certificate" disabled={isClosed}>Upload certificate</Upload>
      </div>
      <p className="sub">Never upload a real certificate. Photos are sent to the server to be read.</p>
    </section>
  );
}
