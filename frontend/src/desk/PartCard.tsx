import type { Inspection } from "../backends/types";
import { Action, Upload } from "./controls";
import { sourceOf } from "./Papers";
import { Proofs } from "./Picture";
import { useSheet, useSheetState } from "./sheet";
import { takesPart } from "./words";

const EARLY = "Confirm both papers first. Then you can add a photo of the part itself. It is optional.";
const READY = "Lay the tag flat beside the part. Hold the camera about 45 to 60 degrees above the table, and show all of the part.";

/** How to take the photo: the tag beside the part, and the phone at an angle above them. */
function HowTo() {
  return (
    <div className="how-to" id="part-how">
      <svg viewBox="0 0 264 150" fill="none" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path className="table" d="M8 144h200l48-34H56z" />
        <path className="view" d="M214 34 58 84v36l146 8z" />
        <path className="metal" d="M66 84v26c0 5 9 8 19 8s19-3 19-8V84" />
        <ellipse className="metal" cx="85" cy="84" rx="19" ry="8" />
        <ellipse className="hole" cx="85" cy="84" rx="11" ry="4.5" />
        <path className="paper" d="M112 136h66l24-17h-66z" />
        <path className="code" d="M154 132h18l14-10h-18z" />
        <path className="line" d="M132 128h10M137 124h12" />
        <path className="sight" d="M157 127 211 40" />
        <path className="angle" d="M209 127a52 52 0 0 0-25-44" />
        <rect className="phone" x="190" y="26" width="48" height="11" rx="4" transform="rotate(32 214 31)" />
        <text x="212" y="103">45–60°</text>
      </svg>
    </div>
  );
}

export function PartCard({ inspection: { part, stage } }: { inspection: Inspection }) {
  const sheet = useSheet();
  const { noPartPhotos } = useSheetState();
  const isReady = takesPart(stage);
  const hint = noPartPhotos || (isReady ? READY : stage === "closed" ? "" : EARLY);
  return (
    <section className="panel part-card" aria-labelledby="part-title" data-done={part ? true : undefined}>
      <div className="bar"><h2 id="part-title" tabIndex={-1}>Photo of the part</h2><span className="sub">{sourceOf(part, "Optional")}</span></div>
      {part && <Proofs id="part-proofs" capture={part} />}
      <div className="part-next">
        {isReady && !noPartPhotos && <HowTo />}
        <div>
          {hint && <p id="part-hint" className="sub">{hint}</p>}
          {!noPartPhotos && (
            <div className="buttons" id="part-actions">
              <Action id="part-fixture" disabled={!isReady} onPress={() => sheet.takeSample("part-fixture", "part")}>Use training photo</Action>
              <Upload id="part-upload" kind="part" disabled={!isReady}>Upload part photo</Upload>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
