// The pictures behind each finding. Whatever was read from a photo becomes plain text on the page, never markup.
import { type MouseEvent, useCallback, useContext, useEffect, useRef, useState } from "react";
import type { AgentFinding, Capture } from "../backends/types";
import { EnlargeContext } from "./Enlarged";
import { useSheet } from "./sheet";
import { nameOf } from "./words";

const LOST = "The picture could not be loaded. Press to try again.";
const STRIP_SHAPE = 4; // a picture this many times wider than high opens large enough to read, and scrolls sideways

interface PictureProps {
  captureId: string;
  subject?: string;
  title: string;
  description: string;
}

/** A picture that opens large when it is pressed. */
export function Picture(props: PictureProps) {
  // With its photo as the key, a picture that arrives late can never stand beside another photo.
  return <PictureButton key={`${props.captureId} ${props.subject}`} {...props} />;
}

function PictureButton({ captureId, subject, title, description }: PictureProps) {
  const sheet = useSheet();
  const enlarge = useContext(EnlargeContext);
  const image = useRef<HTMLImageElement>(null);
  const [{ address, isLost }, setFound] = useState<{ address?: string; isLost?: boolean }>({});

  const load = useCallback(
    () => sheet.picture(captureId, subject).then((arrived) => setFound({ address: arrived }), () => setFound({ isLost: true })),
    [sheet, captureId, subject],
  );
  useEffect(() => void load(), [load]);

  const press = ({ currentTarget }: MouseEvent<HTMLButtonElement>) => {
    currentTarget.focus(); // Safari does not do this by itself. The closed dialog gives the focus back to here.
    if (isLost) {
      setFound({});
      void load();
    } else if (address && image.current) {
      const { naturalWidth, naturalHeight } = image.current;
      enlarge({ title, description, address, isStrip: naturalWidth > STRIP_SHAPE * naturalHeight });
    }
  };

  return (
    <button type="button" className="picture" aria-label={isLost ? `${title}: ${LOST}` : `Enlarge: ${title}`} onClick={press}>
      {isLost ? LOST : <img ref={image} src={address} alt="" />}
    </button>
  );
}

/** Who says so. The score is the method's own. It does not say how likely the value is to be right. */
function Origin({ finding: { source, confidence } }: { finding: AgentFinding }) {
  return <small className="origin">{confidence === null ? source : `${source}, score ${Math.round(confidence * 100)}%`}</small>;
}

function PictureOf({ capture: { id }, finding: { subject, claim } }: { capture: Capture; finding: AgentFinding }) {
  return <Picture captureId={id} subject={subject} title={nameOf(subject)} description={claim} />;
}

/** The strip of the photo that one value was read from. */
export function Strip({ id, capture, subject }: { id: string; capture: Capture; subject: string }) {
  const finding = capture.agent_findings?.find((entry) => entry.subject === subject && entry.has_crop);
  return finding && <dd className="strip" id={id}><PictureOf capture={capture} finding={finding} /><Origin finding={finding} /></dd>;
}

/** Every finding about a photo as a card: its picture, the value, our sentence about it, and who says so. */
export function Proofs({ id, capture }: { id: string; capture: Capture }) {
  return (
    <ul className="proofs" id={id}>
      {capture.agent_findings?.map((finding) => (
        <li key={finding.subject} className={finding.has_crop ? "proof" : "proof proof-without-picture"}>
          {finding.has_crop && <PictureOf capture={capture} finding={finding} />}
          <div>
            <h3>{nameOf(finding.subject)}</h3>
            {[finding.value, ...finding.text].filter(Boolean).map((value) => <b key={value}>{value}</b>)}
            <p>{finding.claim}</p>
            <Origin finding={finding} />
          </div>
        </li>
      ))}
    </ul>
  );
}
