// Builds the pages for the server, with Node.js:
//
//     npm run build
//
// dist/app is for the full app and dist/public for the demo. Each holds two pages, which React writes ahead, and the
// folder static/ with their scripts and styles. The Docker image builds them in the same way.
import { rmSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { pathToFileURL } from "node:url";
import { build } from "vite";

const FRONTEND = join(import.meta.dirname, "..");
const DIST = join(FRONTEND, "dist");

/** What a page needs, by the name of its script. */
function filesOf(name, built) {
  const script = built.find((file) => file.isEntry && file.name === name);
  return { script: script.fileName, preloads: script.imports, styles: [...script.viteMetadata.importedCss] };
}

async function buildPages(mode) {
  const [site, ahead] = [join(DIST, mode), join(DIST, `${mode}-ahead`)];
  const options = { root: FRONTEND, mode, logLevel: "warn" };
  const { output } = await build({ ...options, build: { outDir: join(site, "static"), emptyOutDir: true } });
  await build({ ...options, build: { outDir: ahead, emptyOutDir: true, ssr: "src/ahead.tsx", copyPublicDir: false, license: false } });
  const pages = await import(pathToFileURL(join(ahead, "assets/ahead.js")));
  for (const name of ["landing", "desk"]) writeFileSync(join(site, `${name}.html`), pages[name](filesOf(name, output)));
  rmSync(ahead, { recursive: true });
}

rmSync(DIST, { recursive: true, force: true });
await buildPages("app");
await buildPages("public");
