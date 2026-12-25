// Where the page scrolls to when a step leads somewhere.
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { leadTo } from "../src/desk/guide";

const SCREEN_HEIGHT = 800;
const SIDEWAYS_PHONE_HEIGHT = 340;
let scrolledTo: [id: string, where?: ScrollLogicalPosition][];

/** Put an element of the page at this height. jsdom itself lays nothing out. */
function place(id: string, top: number, bottom: number) {
  document.getElementById(id)!.getBoundingClientRect = () => new DOMRect(0, top, 300, bottom - top);
}

beforeEach(() => {
  scrolledTo = [];
  vi.spyOn(Element.prototype, "scrollIntoView").mockImplementation(function note(this: Element, options) {
    scrolledTo = [...scrolledTo, [this.id, (options as ScrollIntoViewOptions).block]];
  });
  vi.stubGlobal("innerHeight", SCREEN_HEIGHT);
  document.body.innerHTML = `
    <ol id="steps"></ol>
    <section id="camera"><h2 id="camera-title" tabindex="-1">Scan the tag</h2></section>
    <details><input id="token"></details>`;
});

afterEach(() => {
  vi.unstubAllGlobals();
  document.body.replaceChildren();
});

test("shows the card together with the steps above it when both fit", () => {
  place("steps", 0, 60);
  place("camera", 80, 640);

  leadTo("camera-title");

  expect(scrolledTo).toEqual([["steps", "start"]]);
  expect(document.activeElement?.id).toBe("camera-title");
});

test("shows the card alone when the steps do not fit as well", () => {
  place("steps", 0, 60);
  place("camera", 80, 760);

  leadTo("camera-title");

  expect(scrolledTo).toEqual([["camera", "center"]]);
});

test("starts at the top of a card that is higher than the screen", () => {
  place("steps", 0, 60);
  place("camera", 80, 1400);

  leadTo("camera-title");

  expect(scrolledTo).toEqual([["camera", "start"]]);
});

test("does not scroll past the camera when the steps come after it, as on a phone held sideways", () => {
  vi.stubGlobal("innerHeight", SIDEWAYS_PHONE_HEIGHT);
  place("camera", 80, 388);
  place("steps", 406, 460);

  leadTo("camera-title");

  expect(scrolledTo).toEqual([["camera", "start"]]);
});

test("opens the fold around a field and puts the cursor there", () => {
  leadTo("token");

  expect(document.querySelector("details")!.open).toBe(true);
  expect(document.activeElement?.id).toBe("token");
});

test("stays where it is when the place is not on the page", () => {
  leadTo("judge-title");

  expect(scrolledTo).toEqual([]);
  expect(document.activeElement).toBe(document.body);
});
