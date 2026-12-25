import { useState } from "react";
import type { Capture, Corrections, Hint, Kind } from "../backends/types";
import { Action } from "./controls";
import { Proofs, Strip } from "./Picture";
import { useSheet, useSheetState } from "./sheet";
import { label } from "./words";

const TITLES: Record<Kind, string> = {
  tag: "Confirm tag reading", certificate: "Confirm certificate reading", part: "Confirm part photo",
};
const LOOK = "Look at each picture. Confirm if the photo is good enough.";
const PART_NOTES = {
  withItsTag: `${LOOK} You confirm the photo and the numbers on the tag, not the part.`,
  withoutTag: `${LOOK} You confirm the photo, not the part. The camera asks for the tag next.`,
  later: `${LOOK} You confirm the photo, not the part.`,
};

/** What the inspector types. An empty field keeps what was read. */
interface Typed {
  part: string;
  serial: string;
}

function correctionsIn({ part, serial }: Typed): Corrections {
  return { ...(part.trim() && { part: part.trim() }), ...(serial.trim() && { serial: serial.trim() }) };
}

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

function CorrectionFields({ typed, onChange }: { typed: Typed; onChange: (typed: Typed) => void }) {
  return (
    <details className="fold" id="corrections">
      <summary>Correct a value before confirming</summary>
      <p id="fix-hint">Leave a field empty to keep what was read. Use letters and digits only. A part number may also have dashes.</p>
      <div className="corrections">
        <Correction id="fix-part" name="Part number" longest={24} value={typed.part} onChange={(part) => onChange({ ...typed, part })} />
        <Correction id="fix-serial" name="Serial number" longest={18} value={typed.serial}
          onChange={(serial) => onChange({ ...typed, serial })} />
      </div>
    </details>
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

/** What was read from the tag or the certificate, beside the photo of it. */
function PaperReading({ paper, hints }: { paper: Capture; hints: Hint[] }) {
  const { photo } = useSheetState();
  return (
    <>
      <p>{paper.reason}</p>
      {photo?.captureId === paper.id && <img className="own-photo" src={photo.address} alt={`The ${paper.kind} that was read`} />}
      <dl className="fields">
        <Reading id="part-strip" name="Part number" value={paper.raw.part} subject="part_number" capture={paper} hints={hints} />
        <Reading id="serial-strip" name="Serial number" value={paper.raw.serial} subject="serial_number" capture={paper} hints={hints} />
      </dl>
    </>
  );
}

function PartReading({ part, note }: { part: Capture; note: string }) {
  return <><p>{note}</p><Proofs id="candidate-proofs" capture={part} /></>;
}

interface CandidateProps {
  pending: Capture;
  hints: Hint[];
  /** Whether no tag is confirmed yet. A photo of the part then also counts for the numbers on the tag beside it. */
  needsTag: boolean;
}

/**
 * The one card that needs the inspector now: a reading that is not confirmed yet.
 * Give it the reading's id as its key. Then a typed correction can never reach another reading.
 */
export function Candidate({ pending, hints, needsTag }: CandidateProps) {
  const sheet = useSheet();
  const [typed, setTyped] = useState<Typed>({ part: "", serial: "" });
  const isPart = pending.kind === "part";
  const showsItsTag = Boolean(pending.raw.part && pending.raw.serial);
  const note = needsTag ? PART_NOTES[showsItsTag ? "withItsTag" : "withoutTag"] : PART_NOTES.later;
  return (
    <section className="panel candidate" id="candidate" aria-labelledby="candidate-title" tabIndex={-1}>
      <div className="bar"><h2 id="candidate-title">{TITLES[pending.kind]}</h2><span className="sub">{label(pending.source)}</span></div>
      {isPart ? <PartReading part={pending} note={note} /> : <PaperReading paper={pending} hints={hints} />}
      {(!isPart || (needsTag && showsItsTag)) && <CorrectionFields typed={typed} onChange={setTyped} />}
      <div className="buttons">
        <Action id="confirm" onPress={() => sheet.confirm(pending.id, correctionsIn(typed))}>Confirm</Action>
        <Action id="retake" quiet onPress={() => sheet.retake(pending)}>Retake</Action>
      </div>
    </section>
  );
}
