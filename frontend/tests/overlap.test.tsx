// What must not happen when two things overlap: two presses, or an action and the changes of another tab.
import { act, fireEvent, screen } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import type { Backend, Inspection } from "../src/backends/types";
import { answers, openWorksheet } from "./page";

/** Leave the page and come back to it. It then asks for changes made elsewhere. */
const comeBack = () => act(async () => { fireEvent(document, new Event("visibilitychange")); });
const later = () => Promise.withResolvers<Inspection>();

test("one action runs at a time, however often and wherever the inspector presses", async () => {
  const confirming = later();
  const confirm = vi.fn<Backend["confirm"]>(() => confirming.promise);
  const retake = vi.fn<Backend["retake"]>(async () => answers.opened);
  const page = await openWorksheet({ open: async () => answers.tag_waiting, confirm, retake });
  await page.press("New inspection");
  for (const button of ["Confirm", "Confirm", "Retake"]) await page.press(button);
  await act(async () => confirming.resolve(answers.tag_confirmed));
  expect([confirm.mock.calls.length, retake.mock.calls.length]).toEqual([1, 0]);
  expect(page.value("Part tag", "Serial number")).toBe("00482");
});

test("another tab's change that arrives during an action waits for the end of that action", async () => {
  const [change, reading] = [later(), later()];
  const page = await openWorksheet({ open: async () => answers.opened, load: () => change.promise, takeSample: () => reading.promise });
  await page.press("New inspection");
  await comeBack();
  await page.press("Read training QR");
  await act(async () => change.resolve(answers.tag_confirmed));
  expect(page.value("Part tag", "Serial number"), "the page stays as it was when the inspector pressed").toBe("Not captured");
  await act(async () => reading.resolve(answers.tag_waiting));
  expect(page.value("Confirm tag reading", "Serial number")).toBe("00482");
});

test("a late answer about the last inspection never takes the place of the new one", async () => {
  const late = later();
  const open = vi.fn<Backend["open"]>(async () => ({ ...answers.opened, id: "new" })).mockResolvedValueOnce(answers.opened);
  const page = await openWorksheet({ open, load: () => late.promise });
  await page.press("New inspection");
  await comeBack();
  await page.press("New inspection");
  await act(async () => late.resolve(answers.tag_confirmed));
  expect(screen.getByText("Case new")).toBeDefined();
  expect(page.value("Part tag", "Serial number")).toBe("Not captured");
});

test("coming back during an action asks the server nothing more", async () => {
  const load = vi.fn<Backend["load"]>(async () => answers.opened);
  const page = await openWorksheet({ open: async () => answers.opened, load, takeSample: () => later().promise });
  await page.press("New inspection");
  await page.press("Read training QR");
  await comeBack();
  expect(load).not.toHaveBeenCalled();
});

test("a photo that was picked while another tab went on is still answered", async () => {
  const upload = vi.fn<Backend["upload"]>(async () => { throw new Error("A tag capture is not expected."); });
  const page = await openWorksheet({ open: async () => answers.opened, load: async () => answers.tag_confirmed, upload });
  await page.press("New inspection");
  const picker = page.card("Part tag").querySelector<HTMLInputElement>("input[type=file]")!;
  await comeBack(); // a phone does this when its camera closes, and only then gives the photo to the page
  expect(screen.queryByRole("button", { name: "Upload tag photo" })).toBeNull();
  await page.user.upload(picker, new File(["a photo"], "photo.png", { type: "image/png" }));
  expect(upload).toHaveBeenCalledOnce();
  expect(page.status()).toBe("A tag capture is not expected.");
});
