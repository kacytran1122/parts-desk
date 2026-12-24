import react from "@vitejs/plugin-react";
import { fileURLToPath } from "node:url";
import type { Plugin, ViteDevServer } from "vite";
import { defineConfig } from "vitest/config";

const at = (path: string) => fileURLToPath(new URL(path, import.meta.url));
// For `npm run dev`. The browser's own Host header has to stay, because the app refuses requests from other sites.
const PYTHON_SERVER = { target: "http://127.0.0.1:8000", changeOrigin: false };
const ADDRESSES = new Map([["/", "landing"], ["/desk", "desk"]]); // the same as on the real server

/** While you work on the pages, React writes them anew for every visit. */
async function pageOnDemand(server: ViteDevServer, name: string) {
  const pages = await server.ssrLoadModule("/src/ahead.tsx");
  const page: string = pages[name]({ script: `src/${name}/main.tsx`, preloads: [], styles: [] });
  // Vite's own scripts. It gets an empty page for them, because it would change the addresses in ours.
  const head = await server.transformIndexHtml("/", "<head></head>");
  return page.replace("<head>", () => head.replace("</head>", ""));
}

const pagesOnDemand: Plugin = {
  name: "pages-on-demand",
  configureServer(server) {
    server.middlewares.use((request, response, next) => {
      const [path = ""] = (request.url ?? "").split("?");
      const name = ADDRESSES.get(path.replace(/(.)\/$/, "$1")); // "/desk/" is "/desk", too
      if (!name) return next();
      pageOnDemand(server, name).then((page) => response.setHeader("Content-Type", "text/html").end(page)).catch(next);
    });
  },
};

// Two servers have the same pages. `--mode public` is for the demo, which keeps its cases in the browser.
export default defineConfig(({ mode }) => ({
  appType: "custom", // there are no HTML files
  base: "/static/",
  envDir: false,
  plugins: [react(), pagesOnDemand],
  resolve: { alias: { "#backend": at(`./src/backends/${mode === "public" ? "browser" : "server"}.ts`) } },
  build: {
    assetsInlineLimit: 0, // the security policy allows no data: addresses
    cssMinify: false, // minifiers still get scroll animations wrong
    license: { fileName: "assets/licenses.md" },
    modulePreload: { polyfill: false },
    rolldownOptions: {
      input: { landing: at("./src/landing/main.tsx"), desk: at("./src/desk/main.tsx") },
      // Plain names, because the browser asks for every file whether it is still current.
      output: {
        entryFileNames: "assets/[name].js",
        chunkFileNames: "assets/[name].js",
        assetFileNames: "assets/[name][extname]",
        codeSplitting: { groups: [{ name: "react", test: /node_modules/, priority: 1 }, { name: "shared", minShareCount: 2 }] },
      },
    },
  },
  server: { proxy: { "/api": PYTHON_SERVER, "/static/fixtures": PYTHON_SERVER } },
  test: {
    environment: "jsdom",
    setupFiles: ["./tests/setup.ts"],
    restoreMocks: true,
    unstubGlobals: true,
    coverage: { reporter: "text", include: ["src/**/*.{ts,tsx}"], exclude: ["src/*/main.tsx"], thresholds: { statements: 80, branches: 80 } },
  },
}));
