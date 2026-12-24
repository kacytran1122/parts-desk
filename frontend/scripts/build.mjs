// Builds the pages for both sites and puts them where the app and Vercel serve them from:
//
//     npm run build
//
// The result is part of the repo, so neither the app, nor its Docker image, nor Vercel needs Node.js.
// GitHub builds it again for every change and fails when the two differ.
import { cpSync, mkdirSync, readdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { basename, join } from "node:path";
import { pathToFileURL } from "node:url";
import { build } from "vite";

const FRONTEND = join(import.meta.dirname, "..");
const DIST = join(FRONTEND, "dist");
const APP = join(FRONTEND, "../src/partsdesk/static");
const SITE = join(FRONTEND, "../web/public");
const FIXTURES = join(APP, "fixtures"); // the training photos, drawn by scripts/make_fixtures.py

/** Build one site, with both pages already filled in. */
async function buildSite(mode) {
  const [site, ahead] = [join(DIST, mode), join(DIST, `${mode}-ahead`)];
  const options = { root: FRONTEND, mode, logLevel: "warn" };
  await build({ ...options, build: { outDir: site, emptyOutDir: true } });
  await build({ ...options, build: { outDir: ahead, emptyOutDir: true, ssr: "src/ahead.tsx", copyPublicDir: false, license: false } });
  const pages = await import(pathToFileURL(join(ahead, "assets/ahead.js")));
  for (const [file, page] of [["index.html", pages.landing()], ["desk.html", pages.desk()]]) {
    const html = readFileSync(join(site, file), "utf8");
    writeFileSync(join(site, file), html.replace("<!--page-->", () => page));
  }
  return site;
}

/** Empty a folder, except for what is not built here. */
function clear(folder, kept) {
  for (const name of readdirSync(folder)) if (name !== kept) rmSync(join(folder, name), { recursive: true });
}

// Both are built before anything is replaced, so that a mistake never leaves the two sites with different pages.
const [app, site] = [await buildSite("app"), await buildSite("public")];

clear(APP, basename(FIXTURES));
cpSync(app, APP, { recursive: true });

clear(SITE);
cpSync(site, join(SITE, "static"), { recursive: true, filter: (path) => !path.endsWith(".html") });
mkdirSync(join(SITE, "desk"));
cpSync(join(site, "index.html"), join(SITE, "index.html"));
cpSync(join(site, "desk.html"), join(SITE, "desk/index.html"));
// The public site checks no parts, so it does without the photo of one.
cpSync(FIXTURES, join(SITE, "static/fixtures"), { recursive: true, filter: (path) => !basename(path).startsWith("part.") });
