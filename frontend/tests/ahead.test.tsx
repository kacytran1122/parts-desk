// Both pages are built ahead as plain HTML, so that nobody waits for a script to see them. React then takes over
// the same page. When the two differ, it reports that on the console, and tests/setup.ts fails the test.
import { act } from "@testing-library/react";
import { hydrateRoot } from "react-dom/client";
import { expect, test } from "vitest";
import { desk, landing } from "../src/ahead";
import { backend as browser } from "../src/backends/browser";
import { backend as server } from "../src/backends/server";
import { Desk } from "../src/desk/Desk";
import { Landing } from "../src/landing/Landing";

test.each([
  ["landing page", landing(), <Landing key="landing" />, "Does the paper match the part?"],
  ["worksheet of the app", desk(server), <Desk key="app" backend={server} />, "Check the tag, then the paper"],
  ["worksheet of the public site", desk(browser), <Desk key="public" backend={browser} />, "Check the tag, then the paper"],
])("React continues with the %s that was built ahead", async (_, html, page, title) => {
  const place = document.createElement("div");
  place.innerHTML = html;
  document.body.append(place);
  const heading = place.querySelector("h1");
  expect(heading?.textContent).toBe(title);
  const root = await act(async () => hydrateRoot(place, page));
  expect(place.querySelector("h1"), "the page was not built a second time").toBe(heading);
  await act(async () => root.unmount());
  place.remove();
});

test("the public worksheet says at once where its cases are", () => {
  expect(desk(browser)).toContain("Cases stay in this browser.");
  expect(desk(server)).not.toContain("Cases stay in this browser.");
});
