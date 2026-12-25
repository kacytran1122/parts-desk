// The camera comes first: its live picture, the shape of what it looks for, and one button that takes the photo.
import { useRef } from "react";
import type { Kind } from "../backends/types";
import { type Camera, type Problem, useCamera } from "./camera";
import { Icon, Upload } from "./controls";
import { Samples } from "./Samples";
import { SCENES, type Shape } from "./scenes";
import { useSheet, useSheetState } from "./sheet";

const PROBLEMS: Record<Problem, readonly [title: string, advice: string]> = {
  blocked: ["The camera is blocked", "Allow camera access or use a photo."],
  missing: ["No camera found", "Connect a camera or use a photo."],
  busy: ["The camera does not answer", "Close other camera apps and retry."],
  stopped: ["The camera has stopped", "Try again, or choose a photo."],
  unsupported: ["No live camera here", "Browsers only allow it on a secure address (https). Choose a photo instead."],
};
const PICTURE = "M4 5h16v14H4zM4 16l5-5 4 4 2.5-2.5L20 17M15 9.2h.01";
const SWITCH = "M4 8h3.2L9 5h6l1.8 3H20v11H4zM9 13a3 3 0 0 1 5.4-1.6M15 13.6a3 3 0 0 1-5.4 1.6";
const CORNER = 0.17; // of the paper's height
const isProblem = (look: string): look is Problem => look in PROBLEMS;

/** The shape over the camera's picture: a paper with the squares printed on it, or the part and its tag. */
function Outline({ size: [width, height], squares, ghosts = [] }: Shape) {
  const arm = height * CORNER;
  const [right, bottom] = [width - arm, height - arm];
  return (
    <svg className="outline" viewBox={`0 0 ${width} ${height}`} aria-hidden="true">
      <path className="outline-shade" fillRule="evenodd" d={`M-9000-9000h20000v20000h-20000zM0 0v${height}h${width}V0z`} />
      {squares.map(([x, y, edge]) => <rect key={`${x} ${y}`} x={x} y={y} width={edge} height={edge} rx="6" />)}
      {ghosts.map(({ name, lines, at: [x, y] }) => (
        <g key={name} className="outline-ghost"><path d={lines} /><text x={x} y={y}>{name}</text></g>
      ))}
      <path className="outline-corners"
        d={`M0 ${arm}V0H${arm}M${right} 0H${width}V${arm}M${width} ${bottom}V${height}H${right}M${arm} ${height}H0V${bottom}`} />
    </svg>
  );
}

/** The way on without this photo: back to the results, or at the start, the tag without its part. */
function OtherWay({ subject }: { subject: Kind }) {
  const sheet = useSheet();
  const { inspection, noPartPhotos } = useSheetState();
  const button = (words: string, to: Kind | null) =>
    <button type="button" className="cta-quiet finder-other" onClick={() => sheet.photograph(to)}>{words}</button>;
  if (inspection?.stage === "review_ready") return button("Back to the results", null);
  if (inspection?.staged?.length && subject === "tag") return button("Back to part review", null);
  if (subject === "certificate" || inspection?.staged?.length || noPartPhotos) return null;
  return subject === "part" ? button("Scan only the tag", "tag") : button("Scan the part with its tag", "part");
}

function CameraChoice({ camera: { devices, deviceId, choose } }: { camera: Camera }) {
  if (devices.length < 2) return null;
  return (
    <label className="camera-choice">
      <Icon lines={SWITCH} /><span className="unseen">Camera</span>
      <select value={deviceId} onChange={(event) => choose(event.target.value)}>
        {devices.map((device) => <option key={device.deviceId} value={device.deviceId}>{device.label}</option>)}
      </select>
    </label>
  );
}

function Trouble({ problem, onRetry }: { problem: Problem; onRetry: () => void }) {
  const [title, advice] = PROBLEMS[problem];
  return (
    <div className="trouble" role="alert">
      <b>{title}</b>
      <p>{advice}</p>
      {problem !== "unsupported" && <button type="button" className="cta-quiet" onClick={onRetry}>Try again</button>}
    </div>
  );
}

/**
 * It stays on the page, hidden, while it has nothing to look for.
 * A phone gives a picked photo to the page only after its picker has closed, and by then another tab may have gone on.
 */
export function Finder({ subject }: { subject: Kind | null }) {
  const sheet = useSheet();
  const { isAboutPhoto, isReady, message, photo, working } = useSheetState();
  const heading = useRef<HTMLHeadingElement>(null);
  const camera = useCamera(isReady && subject !== null);
  const kind = subject ?? "tag";
  const { title, hint, ...shape } = SCENES[kind];
  const photoBeingRead = photo?.captureId === null ? photo.address : null;
  const look = photoBeingRead ? "reading" : camera.state;
  const takePhoto = () => {
    if (camera.state === "live") void sheet.upload("shutter", kind, camera.takePhoto);
  };
  const tryAgain = () => {
    heading.current?.focus({ preventScroll: true }); // the button that was pressed goes away
    camera.retry();
  };
  return (
    <section id="camera" className="finder" aria-labelledby="camera-title" hidden={!subject} data-look={look}>
      <div className="finder-head">
        <h2 id="camera-title" ref={heading} tabIndex={-1}>{title}</h2>
        {/* A screen reader hears the message from the status line. */}
        {message && isAboutPhoto && !working ? <p className="finder-message" aria-hidden="true">{message}</p> : !sheet.quick ? <p id="camera-hint">{hint}</p> : kind === "part" && <p id="camera-hint">Tag optional</p>}
        <CameraChoice camera={camera} />
      </div>
      <div className="finder-view">
        <video ref={camera.video} onLoadedData={camera.onPicture} autoPlay muted playsInline aria-hidden="true" />
        {isProblem(look) && !sheet.quick && <img className="example" src={kind === "part" ? "/static/img/part.webp" : kind === "tag" ? "/static/fixtures/tag.png" : "/static/fixtures/clean.png"} alt="" />}
        {photoBeingRead && <img src={photoBeingRead} alt="" />}
      </div>
      <div className="finder-aim">
        {(look === "live" || (sheet.quick && isProblem(look))) && <Outline {...shape} {...(sheet.quick && kind === "part" ? { ghosts: [] } : {})} />}
        {look === "starting" && <p className="finder-wait"><b>Starting the camera…</b>Your browser may ask you to allow it.</p>}
        {look === "reading" && <p className="finder-wait"><b>Reading the photo…</b></p>}
        {isProblem(look) && <Trouble problem={look} onRetry={tryAgain} />}
      </div>
      <div className="finder-hand">
        <Upload key={sheet.quick ? subject : "upload"} kind={kind}><Icon lines={PICTURE} />{sheet.quick ? "Upload photo or video" : "Choose a photo"}</Upload>
        {!isProblem(camera.state) && (
          <button id="shutter" type="button" className="shutter" aria-label={`Take a photo of the ${kind}`}
            aria-disabled={look !== "live" || undefined} onClick={takePhoto} />
        )}
        <Samples kind={kind} />
        {subject && <OtherWay subject={subject} />}
      </div>
    </section>
  );
}
