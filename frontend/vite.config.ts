import react from "@vitejs/plugin-react";
import { fileURLToPath } from "node:url";
import { defineConfig } from "vitest/config";

const at = (path: string) => fileURLToPath(new URL(path, import.meta.url));
// For `npm run dev`. The browser's own Host header has to stay, because the app refuses requests from other sites.
const PYTHON_SERVER = { target: "http://127.0.0.1:8000", changeOrigin: false };

// Two sites have the same pages. `--mode public` is the one that keeps its cases in the browser.
export default defineConfig(({ mode }) => ({
  base: "/static/",
  envDir: false,
  plugins: [react()],
  resolve: { alias: { "#backend": at(`./src/backends/${mode === "public" ? "browser" : "server"}.ts`) } },
  build: {
    assetsInlineLimit: 0, // the security policy allows no data: addresses
    cssMinify: false, // minifiers still get scroll animations wrong
    license: { fileName: "assets/licenses.md" },
    modulePreload: { polyfill: false },
    rolldownOptions: {
      input: { landing: at("./index.html"), desk: at("./desk.html") },
      // Plain names, because the browser asks for every file whether it is still current.
      output: {
        entryFileNames: "assets/[name].js",
        chunkFileNames: "assets/[name].js",
        assetFileNames: "assets/[name][extname]",
        codeSplitting: { groups: [{ name: "react", test: /node_modules/, priority: 1 }, { name: "shared", minShareCount: 2 }] },
      },
    },
  },
  server: {
    proxy: {
      "/api": PYTHON_SERVER,
      "/static/fixtures": PYTHON_SERVER,
      // The pages have the same addresses as on the real sites.
      "^/(desk)?$": { ...PYTHON_SERVER, bypass: ({ url }) => (url === "/desk" ? "/static/desk.html" : "/static/index.html") },
    },
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./tests/setup.ts"],
    restoreMocks: true,
    unstubGlobals: true,
    coverage: { reporter: "text", include: ["src/**/*.{ts,tsx}"], exclude: ["src/*/main.tsx"], thresholds: { statements: 80, branches: 80 } },
  },
}));
