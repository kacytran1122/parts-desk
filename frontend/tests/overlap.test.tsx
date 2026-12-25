// What must not happen when two things overlap: two presses, or an action and the changes of another tab.
import { act, fireEvent, screen } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import type { Backend, Inspection } from "../src/backends/types";
import { answers, openWorksheet, storage } from "./page";

/** Leave the page and come back to it. It then asks for changes made elsewhere. */
const comeBack = () => act(async () => { fireEvent(document, new Event("visibilitychange")); });
const later = () => Promise.withResolvers<Inspection>();
const memory = () => storage(["parts-desk-2-case", "0123456789ab"]);
/** A server that first has the saved inspection, and then gives another answer. */
const firstThen = (first: Inspection, then: Backend["load"]) => vi.fn<Backend["load"]>(then).mockResolvedValueOnce(first);

test("one action runs at a time, however often and wherever the inspector presses", async () => {
  const confirming = later();
  const confirm = vi.fn<Backend["confirm"]>(() => confirming.promise);
  const retake = vi.fn<Backend["retake"]>(async () => answers.opened);
  const page = await openWorksheet({ load: async () => answers.tag_waiting, memory, confirm, retake });
  for (const button of ["Confirm", "Confirm", "Retake"]) await page.press(button);
  await act(async () => confirming.resolve(answers.tag_confirmed));
  expect([confirm.mock.calls.length, retake.mock.calls.length]).toEqual([1, 0]);
  expect(page.value("Part tag", "Serial number")).toBe("00482");
});

test("another tab's change that arrives during an action waits for the end of that action", async () => {
  const [change, reading] = [later(), later()];
  const page = await openWorksheet({ load: firstThen(answers.opened, () => change.promise), memory, takeSample: () => reading.promise });
  await comeBack();
  await page.press("Training photo");
  await act(async () => change.resolve(answers.tag_confirmed));
  expect(page.card("Scan the tag"), "the page stays as it was when the inspector pressed").toBeDefined();
  await act(async () => reading.resolve(answers.tag_waiting));
  expect(page.value("Confirm tag reading", "Serial number")).toBe("00482");
});

test.each([
  ["Scan only the tag", answers.opened, answers.scan_confirmed, "Scan the certificate"],
  ["Scan the part again", answers.part_confirmed, { ...answers.part_confirmed, stage: "closed" as const }, null],
  ["Scan only the tag", answers.opened, answers.part_confirmed, null],
])("what the camera was told to look for ends with its step: %s", async (choice, first, then, title) => {
  const page = await openWorksheet({
    load: firstThen(first, async () => ({ ...then, last_seq: 99 })), memory, whyNoPartPhotos: async () => "", crop: async () => new Blob([]),
  });
  await page.press(choice);
  await comeBack();
  expect(screen.queryByRole("heading", { name: /^Scan the/ })?.textContent ?? null).toBe(title);
});

test("what the camera was told to look for stays while the step is the same", async () => {
  const page = await openWorksheet({
    load: firstThen(answers.opened, async () => ({ ...answers.opened, last_seq: 99 })), memory, whyNoPartPhotos: async () => "",
  });
  await page.press("Scan only the tag");
  await comeBack();
  expect(page.card("Scan the tag")).toBeDefined();
});

test("a late answer about the last inspection never takes the place of the new one", async () => {
  const late = later();
  const page = await openWorksheet({ load: firstThen(answers.opened, () => late.promise), memory });
  await comeBack();
  await page.press("New inspection");
  await act(async () => late.resolve(answers.tag_confirmed));
  expect(page.card("Scan the tag")).toBeDefined();
  expect(screen.queryByRole("region", { name: "Part tag" })).toBeNull();
});

test("coming back during an action asks the server nothing more", async () => {
  const load = vi.fn<Backend["load"]>(async () => answers.opened);
  const page = await openWorksheet({ open: async () => answers.opened, load, takeSample: () => later().promise });
  await page.press("Training photo");
  await comeBack();
  expect(load).not.toHaveBeenCalled();
});

test("a photo that was picked while another tab went on still counts as what it was picked for", async () => {
  const upload = vi.fn<Backend["upload"]>(async () => { throw new Error("A tag capture is not expected."); });
  const page = await openWorksheet({ load: firstThen(answers.opened, async () => answers.tag_confirmed), memory, upload });
  await page.press("Choose a photo");
  await comeBack(); // a phone does this when its picker closes, and only then gives the photo to the page
  expect(page.card("Scan the certificate")).toBeDefined();
  fireEvent.change(document.querySelector("input[type=file]")!, { target: { files: [new File(["a photo"], "photo.png")] } });
  await act(async () => {});
  expect(upload.mock.calls.map(([, kind]) => kind)).toEqual(["tag"]);
  expect(page.status()).toBe("A tag capture is not expected.");
});
