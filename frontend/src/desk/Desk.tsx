// The inspection worksheet. The backend decides where its cases are kept.
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import type { Backend, Inspection } from "../backends/types";
import { Navbar } from "../shared/Navbar";
import { Candidate } from "./Candidate";
import { Action } from "./controls";
import { EnlargeContext, Enlarged, type Enlargement } from "./Enlarged";
import { ErrorBoundary } from "./ErrorBoundary";
import { Evidence } from "./Evidence";
import { leadTo } from "./guide";
import { Judge } from "./Judge";
import { History, Progress, Summary } from "./Overview";
import { CertificateCard, TagCard } from "./Papers";
import { PartCard } from "./PartCard";
import { SheetContext, useSheet, useSheetState } from "./sheet";
import { Welcome } from "./Welcome";
import { Worksheet } from "./worksheet";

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
      <label htmlFor="token">Operator token</label>
      <input id="token" ref={field} type="password" autoComplete="off" onInput={(event) => sheet.signIn(event.currentTarget.value.trim())} />
    </details>
  );
}

/** Messages. While an action runs, its button shows that, and only a screen reader hears it from here. */
function Status() {
  const { message, working } = useSheetState();
  return <p id="status" className="status" role="status" aria-live="polite" data-working={working !== null || undefined}>{message}</p>;
}

function CaseOnTheDesk({ inspection }: { inspection: Inspection }) {
  const { next, working } = useSheetState();
  useLayoutEffect(() => {
    if (next) leadTo(next.place);
  }, [next]);
  const { pending, judge } = inspection;
  return (
    <section id="desk" aria-busy={working !== null || undefined}>
      <Progress inspection={inspection} />
      <Summary inspection={inspection} />
      {pending && <Candidate key={pending.id} pending={pending} />}
      {judge && <Judge judge={judge} />}
      <div className="grid">
        <div className="column">
          <TagCard inspection={inspection} />
          <CertificateCard inspection={inspection} />
        </div>
        <Evidence inspection={inspection} />
      </div>
      <PartCard inspection={inspection} />
      <History inspection={inspection} />
    </section>
  );
}

function Page({ needsToken, notice }: Pick<Backend, "needsToken" | "notice">) {
  const sheet = useSheet();
  const { inspection } = useSheetState();
  return (
    <main id="main" className="wrap">
      <section className="desk-head">
        <div>
          <p className="eyebrow">Inspection worksheet</p>
          <h1>Check the tag, <span>then the paper</span></h1>
          <p className="lead">Confirm what was read from each photo. Every finding stands on its own evidence, and you make the call.</p>
        </div>
        <Action id="new" onPress={sheet.open}>New inspection</Action>
      </section>
      {notice && <p className="sub">{notice}</p>}
      {needsToken && <Access />}
      <Status />
      {inspection ? <ErrorBoundary key={inspection.id}><CaseOnTheDesk inspection={inspection} /></ErrorBoundary> : <Welcome />}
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
        <Navbar><span className="pill">Training drill</span><span className="spacer" /></Navbar>
        <Page needsToken={backend.needsToken} notice={backend.notice} />
        <Enlarged picture={enlarged} onClose={() => setEnlarged(null)} />
      </EnlargeContext>
    </SheetContext>
  );
}
