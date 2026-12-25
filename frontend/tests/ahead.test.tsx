// React writes both pages ahead, so that nobody waits for a script to see them, and then continues in the browser with
// the same page. When the two differ, it reports that on the console, and tests/setup.ts fails the test.
import { act } from "@testing-library/react";
import { hydrateRoot } from "react-dom/client";
import { expect, test } from "vitest";
import { desk, landing } from "../src/ahead";
import { backend as browser } from "../src/backends/browser";
import { backend as server } from "../src/backends/server";
import { Desk } from "../src/desk/Desk";
import { Landing } from "../src/landing/Landing";

const FILES = { script: "assets/page.js", preloads: ["assets/react.js"], styles: ["assets/page.css"] };
const opened = (page: string) => new DOMParser().parseFromString(page, "text/html");

test.each([
  ["landing page", landing(FILES), <Landing key="landing" />, "Does the paper match the part?"],
  ["worksheet of the app", desk(FILES, server), <Desk key="app" backend={server} />, "Inspection worksheet"],
  ["worksheet of the public demo", desk(FILES, browser), <Desk key="public" backend={browser} />, "Inspection worksheet"],
])("React continues with the %s that it wrote ahead", async (_, written, page, title) => {
  const place = document.importNode(opened(written).querySelector("#root")!, true);
  document.body.append(place);
  const heading = place.querySelector("h1");
  expect(heading?.textContent).toBe(title);
  const root = await act(async () => hydrateRoot(place, page));
  expect(place.querySelector("h1"), "the page was not built a second time").toBe(heading);
  await act(async () => root.unmount());
  place.remove();
});

test.each([
  ["landing page", landing(FILES), "Parts Desk · Does the paper match the part?"],
  ["worksheet", desk(FILES), "Inspection worksheet · Parts Desk"],
])("React writes everything around the %s too", (_, written, title) => {
  const page = opened(written);
  expect(page.compatMode, "without a doctype, browsers imitate their oldest versions").toBe("CSS1Compat");
  expect([page.title, page.documentElement.lang]).toEqual([title, "en"]);
  expect(page.querySelector("meta[name=viewport]")?.getAttribute("content")).toBe("width=device-width, initial-scale=1");
  expect(Array.from(page.scripts, (script) => [script.getAttribute("src"), script.type])).toEqual([
    ["/static/theme.js", ""], ["/static/assets/page.js", "module"],
  ]);
  const linked = (kind: string) => Array.from(page.head.querySelectorAll(`link[rel=${kind}]`), (link) => link.getAttribute("href"));
  expect([linked("stylesheet"), linked("modulepreload")]).toEqual([["/static/assets/page.css"], ["/static/assets/react.js"]]);
});

test("the worksheet shows its camera at once, before any script has run", () => {
  expect(opened(desk(FILES)).querySelector("#camera:not([hidden]) h2")?.textContent).toBe("Scan the part");
});

test("the public worksheet says at once where its cases are", () => {
  expect(desk(FILES, browser)).toContain("Cases stay in this browser.");
  expect(desk(FILES, server)).not.toContain("Cases stay in this browser.");
});
