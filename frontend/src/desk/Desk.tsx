// The inspection worksheet. The camera comes first, and the results follow. The backend decides where cases are kept.
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import type { Backend, Inspection } from "../backends/types";
import { Navbar } from "../shared/Navbar";
import { Candidate } from "./Candidate";
import { Action } from "./controls";
import { EnlargeContext, Enlarged, type Enlargement } from "./Enlarged";
import { ErrorBoundary } from "./ErrorBoundary";
import { Evidence } from "./Evidence";
import { Finder } from "./Finder";
import { leadTo } from "./guide";
import { Judge } from "./Judge";
import { History, Progress, Summary } from "./Overview";
import { CertificateCard, TagCard } from "./Papers";
import { PartCard } from "./PartCard";
import { Review, OutlineReview } from "./Review";
import { Rehearse } from "./Rehearse";
import { SheetContext, useSheet, useSheetState } from "./sheet";
import { STEP_OF_STAGE } from "./words";
import { subjectOf, Worksheet } from "./worksheet";

function Access() {
  const sheet = useSheet();
  const field = useRef<HTMLInputElement>(null);
  // React's onChange runs at every letter. The browser's own "change" waits until the whole token is there.
  useEffect(() => {
    const token = field.current;
    const signedIn = () => void sheet.restore();
    token?.addEventListener("change", signedIn);
    return () => token?.removeEventListener("change", signedIn);
  }, [sheet]);
  return (
    <details className="access">
      <summary>Inspector access</summary>
      <p>This server reads photos only for people who have its token.</p>
      <label htmlFor="token">Operator token</label>
      <input id="token" ref={field} type="password" autoComplete="off" onInput={(event) => sheet.signIn(event.currentTarget.value.trim())} />
    </details>
  );
}

/** Messages. Where the page already shows them, only a screen reader hears them from here. */
function Status({ isCameraOpen }: { isCameraOpen: boolean }) {
  const { isAboutPhoto, message, working } = useSheetState();
  const isUnseen = (isCameraOpen && isAboutPhoto) || working !== null;
  return <p id="status" className={isUnseen ? "unseen" : "status"} role="status" aria-live="polite">{message}</p>;
}

/** Before a certificate is confirmed, only a photo of one that could not be used is worth a look. */
const hasResults = ({ certificate, latest_certificate_attempt: attempt, pending, stage }: Inspection) =>
  Boolean(certificate) || stage === "closed" || (attempt && attempt.id !== pending?.id);

function Results({ inspection }: { inspection: Inspection }) {
  const { noPartPhotos } = useSheetState();
  const { certificate, judge, part, stage, tag } = inspection;
  return (
    <>
      <Summary inspection={inspection} />
      {judge && <Judge judge={judge} />}
      {(part || (certificate && !noPartPhotos)) && <PartCard inspection={inspection} />}
      <div className="grid">
        <div className="column">
          {tag && <TagCard tag={tag} />}
          {certificate && <CertificateCard certificate={certificate} stage={stage} />}
          {noPartPhotos && <p className="sub">{noPartPhotos}</p>}
        </div>
        <Evidence inspection={inspection} />
      </div>
      <History inspection={inspection} />
    </>
  );
}

/** Before there are results: what was scanned so far. */
function Scanned({ inspection }: { inspection: Inspection }) {
  const { part, tag } = inspection;
  return <>{tag && <TagCard tag={tag} />}{part && <PartCard inspection={inspection} />}</>;
}

function CaseOnTheDesk({ inspection }: { inspection: Inspection }) {
  const sheet = useSheet();
  const { extra } = useSheetState();
  const { hints = [], pending, stage, tag, staged, certificate } = inspection;
  if (sheet.quick) {
    const object = staged?.find((entry) => entry.kind === "part");
    if (object && stage === "awaiting_tag" && !pending && extra !== "tag") {
      return <section id="review" tabIndex={-1} className="panel review-sheet object-review">
        <div className="bar"><h2>Part review</h2><span className="tone" data-tone="warn">ID unverified</span></div>
        <OutlineReview part={object} standalone />
        <div className="buttons">
          <Action id="new" onPress={sheet.startOver}>Scan another part</Action>
          <Action id="export" quiet onPress={sheet.exportReport}>Export visual report</Action>
          <Action id="add-tag" quiet onPress={() => sheet.photograph("tag")}>Add tag</Action>
        </div>
      </section>;
    }
    if ((pending?.kind === "certificate" && staged?.length) || (certificate && !pending)) {
      return <Review key={pending?.id ?? certificate?.id} inspection={inspection} />;
    }
    if (!pending) return null;
  }
  if (!(stage in STEP_OF_STAGE)) throw new Error("The answer was no inspection."); // the boundary around this says so
  return (
    <>
      {pending && <Candidate key={pending.id} pending={pending} hints={hints} needsTag={!tag} />}
      {hasResults(inspection) ? <Results inspection={inspection} /> : <Scanned inspection={inspection} />}
    </>
  );
}

/** What holds in every step. The results have buttons of their own, so there it needs none. */
function Foot({ notice }: { notice: string }) {
  const sheet = useSheet();
  const { earlier, inspection } = useSheetState();
  if (sheet.quick) {
    if (inspection?.pending || inspection?.certificate) return null;
    if (inspection?.staged?.length && inspection.stage === "awaiting_tag") return null;
    return <div className="desk-foot">
      <p className="sub">Never scan a real certificate. A photo goes to the server when you press the button. Cases stay in this browser.</p>
      {earlier && <Action id="earlier" quiet onPress={sheet.openEarlier}>Last review</Action>}
      {inspection && <Action id="new" quiet onPress={sheet.startOver}>Start over</Action>}
    </div>;
  }
  const isWithoutResults = !inspection || !hasResults(inspection);
  return (
    <div className="desk-foot">
      <div>
        <p className="sub">Never scan a real certificate. A photo goes to the server when you press the button.</p>
        {notice && <p className="sub">{notice}</p>}
      </div>
      {isWithoutResults && earlier && <Action id="earlier" quiet onPress={sheet.openEarlier}>Open the last inspection</Action>}
      {isWithoutResults && inspection && <Action id="new" quiet onPress={sheet.startOver}>New inspection</Action>}
    </div>
  );
}

function Page({ needsToken, notice }: Pick<Backend, "needsToken" | "notice">) {
  const sheet = useSheet();
  const state = useSheetState();
  const { inspection, next, working } = state;
  const subject = subjectOf(state);
  useLayoutEffect(() => {
    if (next) leadTo(next.place);
  }, [next]);
  return (
    <main id="main" className="wrap">
      <h1 className="unseen">Inspection worksheet</h1>
      <Status isCameraOpen={subject !== null} />
      <div id="desk" aria-busy={working !== null || undefined}>
        {!sheet.quick && <Progress inspection={inspection} />}
        <Finder subject={subject} />
        {inspection && <ErrorBoundary key={inspection.id}><CaseOnTheDesk inspection={inspection} /></ErrorBoundary>}
        <Foot notice={notice} />
        {needsToken && <Access />}
        {!inspection && !sheet.quick && <Rehearse />}
      </div>
    </main>
  );
}

export function Desk({ backend }: { backend: Backend }) {
  const [sheet] = useState(() => new Worksheet(backend));
  const [enlarged, setEnlarged] = useState<Enlargement | null>(null);

  useEffect(() => {
    void sheet.restore();
    // Another tab may have changed this case. Check when the inspector comes back instead of polling,
    // so an idle worksheet lets the server scale to zero.
    const comeBack = () => {
      if (document.visibilityState === "visible") void sheet.refresh();
    };
    document.addEventListener("visibilitychange", comeBack);
    return () => document.removeEventListener("visibilitychange", comeBack);
  }, [sheet]);

  return (
    <SheetContext value={sheet}>
      <EnlargeContext value={setEnlarged}>
        <a className="skip-link" href="#main">Skip to the worksheet</a>
        <Navbar><span className="pill">Training</span><span className="spacer" /></Navbar>
        <Page needsToken={backend.needsToken} notice={backend.notice} />
        <Enlarged picture={enlarged} onClose={() => setEnlarged(null)} />
      </EnlargeContext>
    </SheetContext>
  );
}
