// The landing page: one picture for each idea, and few words.
import type { ReactNode } from "react";
import { Brand, Navbar } from "../shared/Navbar";
import { PartStory } from "./PartStory";

const FIXTURES = "/static/fixtures";
const HERO_PICTURE = "A part's tag beside a training certificate. Both say part number 1856M94P01 and serial number 00482, "
  + "so the numbers match. The issuer's section on the certificate is blank, so an inspector has to review it.";

function Start() {
  return <a className="cta" href="/desk">Start inspection</a>;
}

function Hero() {
  return (
    <section className="wrap hero">
      <div className="hero-copy">
        <h1>Does the paper <span>match the part?</span></h1>
        <p className="lead">Scan the part and tag together. Add the certificate to spot mismatches.</p>
        <Start />
        <p className="promise">Training only · Sample photos included</p>
      </div>
      <div className="hero-visual" role="img" aria-label={HERO_PICTURE}>
        <div className="hang-tag" aria-hidden="true">
          <svg viewBox="0 0 60 64"><path d="M30 62C18 44 44 34 30 18 24 11 30 5 36 2" /></svg>
          <p><small>Part number</small><b>1856M94P01</b></p>
          <p><small>Serial number</small><b>00482</b></p>
        </div>
        <div className="browser-frame">
          <div className="frame-bar" aria-hidden="true"><span /><span /><span /></div>
          <div className="sheet">
            <img src={`${FIXTURES}/missing.png`} alt="" width="1200" height="780" fetchPriority="high" />
            <i className="mark mark-part" /><i className="mark mark-serial" />
            <i className="mark mark-footer"><b>Missing section</b></i>
          </div>
        </div>
        <div className="result-note" aria-hidden="true">
          <p><strong>IDs match</strong><span>·</span><strong>Section missing</strong></p>
          <p>Inspector review needed</p>
        </div>
      </div>
    </section>
  );
}

function Step({ number, title, text, children }: { number: number; title: string; text: string; children: ReactNode }) {
  return (
    <li className="step-card">
      {children}
      <h3><span>{number}</span> {title}</h3>
      <p>{text}</p>
    </li>
  );
}

function Steps() {
  return (
    <section className="wrap section" id="how-it-works">
      <h2>How it works</h2>
      <ol className="step-grid">
        <Step number={1} title="Scan the part" text="Keep the tag in frame.">
          <div className="bench">
            <img className="tag-photo" src="/static/img/part.webp" width="1280" height="853" loading="lazy"
              alt="A training part beside its QR tag" />
          </div>
        </Step>
        <Step number={2} title="Add the certificate" text="Include all four corners.">
          <div className="bench">
            <img className="paper-photo" src={`${FIXTURES}/mismatch.png`} width="1200" height="780" loading="lazy"
              alt="A training certificate for the same part number, but with serial number 00428" />
          </div>
        </Step>
        <Step number={3} title="Review the results" text="Compare IDs and check the issuer section.">
          <div className="bench strips">
            <p><small>Tag</small> <b>004<mark>82</mark></b></p>
            <p><small>Certificate</small> <b>004<mark>28</mark></b></p>
            <span className="tone" data-tone="warn">Different values</span>
          </div>
        </Step>
      </ol>
    </section>
  );
}

function Footer() {
  return (
    <footer className="wrap footer">
      <Brand />
      <p>Only inspectors can approve parts.</p>
      <nav aria-label="More"><a href="https://github.com/kacytran1122/parts-desk">Source code</a> <span>AGPL-3.0</span></nav>
    </footer>
  );
}

export function Landing() {
  return (
    <>
      <a className="skip-link" href="#main">Skip to the page</a>
      <Navbar><span className="spacer" /><Start /></Navbar>
      <main id="main">
        <Hero />
        <Steps />
        <details className="measurement">
          <summary className="wrap">See how the part is measured</summary>
          <PartStory />
        </details>
        <div className="wrap launch" id="final-cta"><Start /></div>
      </main>
      <Footer />
    </>
  );
}
