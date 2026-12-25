// Both pages as React writes them for the first visit, so that nobody waits for a script to see a page.
// scripts/build.mjs keeps the result for the server, and `npm run dev` asks for it at every visit.
import { backend as backendOfThisSite } from "#backend";
import type { ReactElement } from "react";
import { renderToString } from "react-dom/server";
import { Desk } from "./desk/Desk";
import { Landing } from "./landing/Landing";
import { type Files, Frame } from "./shared/Frame";

const DESCRIPTION = "A training worksheet for receiving inspection. Compare an aircraft part's tag with its release certificate and see the evidence behind every finding.";

/** React leaves out the first line. Without it, browsers imitate their oldest versions. */
const written = (page: ReactElement) => `<!doctype html>\n${renderToString(page)}\n`;

export const landing = (files: Files) => written(
  <Frame title="Parts Desk · Does the paper match the part?" description={DESCRIPTION} files={files}><Landing /></Frame>,
);
export const desk = (files: Files, backend = backendOfThisSite) => written(
  <Frame title="Inspection worksheet · Parts Desk" files={files}><Desk backend={backend} /></Frame>,
);
