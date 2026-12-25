// `npm run dev` has no HTML files to start from. React writes each page, and Vite adds its own scripts to it.
import type { AddressInfo } from "node:net";
import { dirname } from "node:path";
import { createServer, type ViteDevServer } from "vite";
import { afterAll, beforeAll, expect, test } from "vitest";

let server: ViteDevServer;
let base: string;

beforeAll(async () => {
  const root = dirname(import.meta.dirname);
  server = await createServer({ root, logLevel: "silent", server: { host: "127.0.0.1", port: 0, ws: false } });
  await server.listen();
  base = `http://127.0.0.1:${(server.httpServer!.address() as AddressInfo).port}`;
});
afterAll(() => server.close());

const [LANDING, DESK] = ["<title>Parts Desk · Does the paper match the part?", "<title>Inspection worksheet"];
test.each([["/", LANDING], ["/desk", DESK], ["/?from=mail", LANDING], ["/desk/", DESK]])(
  "the developer server writes %s, and every file in it exists", async (address, title) => {
    const page = await (await fetch(base + address)).text();
    expect(page).toContain(title);
    const files = [...page.matchAll(/(?:src|href)="(\/[^"]+\.[^"]+|\/static\/@[^"]+)"/g)].flatMap(([, file]) => file ?? [])
      .filter((file) => !file.startsWith("/static/fixtures/")); // those come from the Python server
    expect(files).toEqual(expect.arrayContaining(["/static/@vite/client", "/static/theme.js", "/static/favicon.svg"]));
    const answers = await Promise.all(files.map(async (file) => `${(await fetch(base + file)).status} ${file}`));
    expect(answers).toEqual(files.map((file) => `200 ${file}`));
  },
);
