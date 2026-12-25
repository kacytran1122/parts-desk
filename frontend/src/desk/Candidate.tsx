import { useState } from "react";
import type { Capture, Hint, Kind } from "../backends/types";
import { Action } from "./controls";
import { Proofs, Strip } from "./Picture";
import { useSheet, useSheetState } from "./sheet";
import { label } from "./words";

const TITLES: Record<Kind, string> = {
  tag: "Confirm tag reading", certificate: "Confirm certificate reading", part: "Confirm part photo",
};
const PART_PHOTO_NOTE = "Look at each picture. Confirm if the photo is good enough. You confirm the photo, not the part.";

interface CorrectionProps {
  id: string;
  name: string;
  longest: number;
  value: string;
  onChange: (value: string) => void;
}

function Correction({ id, name, longest, value, onChange }: CorrectionProps) {
  return (
    <div>
      <label htmlFor={id}>{name}</label>
      <input id={id} aria-describedby="fix-hint" maxLength={longest} autoComplete="off" autoCapitalize="characters"
        value={value} onChange={(event) => onChange(event.target.value)} />
    </div>
  );
}

interface ReadingProps {
  id: string;
  name: string;
  value: string | null;
  subject: string;
  capture: Capture;
  hints: Hint[];
}

/** One number as it was read, the strip of the photo it was read from, and why it may be wrong. */
function Reading({ id, name, value, subject, capture, hints }: ReadingProps) {
  return (
    <div>
      <dt>{name}</dt>
      <dd>{value ?? "Unread"}</dd>
      <Strip id={id} capture={capture} subject={subject} />
      {hints.filter((hint) => hint.subject === subject).map(({ text }) => <dd key={text} className="doubt">{text}</dd>)}
    </div>
  );
}

/**
 * The one card that needs the inspector now: a reading that is not confirmed yet.
 * Give it the reading's id as its key. Then a typed correction can never reach another reading.
 */
export function Candidate({ pending, hints }: { pending: Capture; hints: Hint[] }) {
  const sheet = useSheet();
  const { photo } = useSheetState();
  const [part, setPart] = useState("");
  const [serial, setSerial] = useState("");
  const isPart = pending.kind === "part";
  const corrections = { ...(part.trim() && { part: part.trim() }), ...(serial.trim() && { serial: serial.trim() }) };
  return (
    <section className="panel candidate" id="candidate" aria-labelledby="candidate-title" tabIndex={-1}>
      <div className="bar"><h2 id="candidate-title">{TITLES[pending.kind]}</h2><span className="sub">{label(pending.source)}</span></div>
      <p>{isPart ? PART_PHOTO_NOTE : pending.reason}</p>
      {isPart ? <Proofs id="candidate-proofs" capture={pending} /> : (
        <>
          {photo?.captureId === pending.id && <img className="own-photo" src={photo.address} alt={`The ${pending.kind} that was read`} />}
          <dl className="fields">
            <Reading id="part-strip" name="Part number" value={pending.raw.part} subject="part_number" capture={pending} hints={hints} />
            <Reading id="serial-strip" name="Serial number" value={pending.raw.serial} subject="serial_number" capture={pending} hints={hints} />
          </dl>
          <details className="fold" id="corrections">
            <summary>Correct a value before confirming</summary>
            <p id="fix-hint">Leave a field empty to keep what was read. Use letters and digits only. A part number may also have dashes.</p>
            <div className="corrections">
              <Correction id="fix-part" name="Part number" longest={24} value={part} onChange={setPart} />
              <Correction id="fix-serial" name="Serial number" longest={18} value={serial} onChange={setSerial} />
            </div>
          </details>
        </>
      )}
      <div className="buttons">
        <Action id="confirm" onPress={() => sheet.confirm(pending.id, corrections)}>Confirm</Action>
        <Action id="retake" quiet onPress={() => sheet.retake(pending)}>Retake</Action>
      </div>
    </section>
  );
}
