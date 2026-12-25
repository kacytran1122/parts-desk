// The object comes first: one photo shows the part, and the tag beside it says which one it is.
import { screen, within } from "@testing-library/react";
import { expect, test } from "vitest";
import { Refused } from "../src/backends/answer";
import type { Backend, Inspection } from "../src/backends/types";
import { connectCameras, shutter } from "./camera";
import { answers, openWorksheet, photo, storage } from "./page";

const checksParts = { whyNoPartPhotos: async () => "" };
const NO_TAG = { part: null, serial: null };
const WAITING = "Confirm part photo";
const ONLY_THE_TAG = "Scan only the tag";
const WITH_THE_PART = "Scan the part with its tag";

const title = () => screen.queryByRole("heading", { name: /^Scan the/ })?.textContent;
const button = (name: string) => screen.queryByRole("button", { name });
const step = () => document.querySelector("#steps [aria-current]")?.textContent;
const openAt = (inspection: Inspection, changes: Partial<Backend> = {}) => openWorksheet({
  ...checksParts, load: async () => inspection, memory: () => storage(["parts-desk-2-case", inspection.id]),
  crop: async () => new Blob([]), ...changes,
});

test("the worksheet starts with the part, and the frame shows where its tag goes", async () => {
  const camera = connectCameras();
  const page = await openWorksheet(checksParts);
  await camera.showPicture();
  expect([title(), step()]).toEqual(["Scan the part", "Part"]);
  expect(page.card("Scan the part").textContent).toMatch(/Lay its tag flat beside it/);
  expect(page.card("Scan the part").querySelector(".outline-ghost")).not.toBeNull();
  expect(shutter().getAttribute("aria-label")).toBe("Take a photo of the part");
});

test("whoever has no aircraft part is told what else will do, and gets the papers for it", async () => {
  const page = await openWorksheet(checksParts);
  const help = page.card("No part at hand?");
  expect(help.textContent).toMatch(/Any small metal ring, nut or tube will do/);
  expect(within(help).getAllByRole("link").map(({ textContent }) => textContent)).toEqual([
    "Practice tag", "Certificate, section missing", "Certificate, section present"]);
  await page.press("Training photo");
  expect(screen.queryByRole("region", { name: "No part at hand?" })).toBeNull();
});

test("one confirmation counts for the part and for the numbers on its tag, and then the certificate comes", async () => {
  const page = await openWorksheet(checksParts);
  await page.press("Training photo");
  expect(page.card(WAITING).textContent).toMatch(/You confirm the photo and the numbers on the tag, not the part\./);
  await page.press("Confirm");
  expect([title(), page.focus(), step()]).toEqual(["Scan the certificate", "camera-title", "Certificate"]);
  expect(page.value("Part tag", "Serial number")).toBe("00482");
  expect(page.card("Photo of the part"), "what was scanned stays in sight").toBeDefined();
});

test("the numbers on the tag can be corrected before they count", async () => {
  const page = await openWorksheet(checksParts);
  await page.press("Training photo");
  await page.user.type(page.correction("Serial number"), "00777");
  await page.press("Confirm");
  const { part, tag } = page.current();
  expect([tag?.confirmed?.serial, part?.confirmed?.serial]).toEqual(["00777", "00482"]);
});

test("when no tag could be read, the card says what follows, and the camera asks for the tag", async () => {
  const page = await openWorksheet(checksParts);
  await page.choose(photo(NO_TAG));
  expect(page.card(WAITING).textContent).toMatch(/The camera asks for the tag next\./);
  expect(page.card(WAITING).querySelector("input"), "there is nothing to correct").toBeNull();
  await page.press("Confirm");
  expect([title(), page.focus(), step()]).toEqual(["Scan the tag", "camera-title", "Part"]);
  await page.press(WITH_THE_PART);
  expect(title(), "another photo can still show both").toBe("Scan the part");
});

test("the tag alone is enough, also after photos of it that were no good", async () => {
  let isSharp = false;
  const page = await openWorksheet({
    ...checksParts, open: async () => answers.opened, load: async () => answers.opened, retake: async () => answers.opened,
    upload: async (_, kind) => { if (!isSharp) throw new Refused("Too blurry.", 422); return answers[`${kind}_waiting`]; },
  });
  await page.press(ONLY_THE_TAG);
  expect([title(), page.focus()]).toEqual(["Scan the tag", "camera-title"]);
  await page.choose();
  expect([title(), page.status()]).toEqual(["Scan the tag", "Too blurry."]);
  isSharp = true;
  await page.choose();
  expect(page.card("Confirm tag reading")).toBeDefined();
  await page.press("Retake");
  expect(title()).toBe("Scan the tag");
  await page.press(WITH_THE_PART);
  expect([title(), button(ONLY_THE_TAG) !== null]).toEqual(["Scan the part", true]);
});

test("after a retake of the part, the plan says what to try next", async () => {
  const { plan } = answers.opened;
  const tagNow = { ...plan!, tasks: [{ ...plan!.tasks[0]!, name: "tag", photo: "tag" as const }, ...plan!.tasks.slice(1)] };
  const page = await openAt(answers.scan_waiting, { retake: async () => ({ ...answers.opened, plan: tagNow }) });
  await page.press("Retake");
  expect([title(), page.focus()]).toEqual(["Scan the tag", "camera-title"]);
});

test("a server that cannot check parts starts with the tag, whatever a plan says", async () => {
  const page = await openWorksheet({ open: async () => answers.opened, load: async () => answers.opened, upload: async () => { throw new Refused("Too blurry.", 422); } });
  expect([title(), step(), button(WITH_THE_PART)]).toEqual(["Scan the tag", "Tag", null]);
  expect(page.card("No paper at hand?")).toBeDefined();
  await page.choose();
  expect([title(), button(WITH_THE_PART)]).toEqual(["Scan the tag", null]);
});

test("whoever is not signed in yet sees the camera, and hears about it with the first photo", async () => {
  const page = await openWorksheet({ whyNoPartPhotos: async () => { throw new Refused("Operator access is required.", 401); } });
  expect([title(), page.status()]).toEqual(["Scan the part", ""]);
  await page.press("Training photo");
  expect([page.status(), page.focus()]).toEqual(["Operator access is required.", "token"]);
});

test("where parts cannot be checked, the first photo after signing in stays here, and the camera asks for the tag", async () => {
  const sent: string[] = [];
  let answer = async (): Promise<string> => { throw new Refused("Operator access is required.", 401); };
  const page = await openWorksheet({
    whyNoPartPhotos: () => answer(), open: async () => { sent.push("open"); return answers.opened; },
    upload: async (_, kind) => { sent.push(kind); return answers[`${kind}_waiting`]; },
  });
  answer = async () => "This server has no part model.";
  await page.choose();
  expect([title(), page.status(), sent]).toEqual(["Scan the tag", "This server has no part model.", []]);
  await page.choose();
  expect(sent).toEqual(["open", "tag"]);
});

test("a saved inspection opens even when nobody can say whether parts can be checked", async () => {
  const page = await openAt(answers.scan_confirmed, { whyNoPartPhotos: async () => { throw new Refused("The demo does not answer.", 503); } });
  expect([title(), page.status()]).toEqual(["Scan the certificate", ""]);
});

test.each([["scan_waiting", "Part"], ["part_waiting", "Review"]] as const)("a photo of the part belongs to the step that it was taken in: %s", async (name, expected) => {
  await openAt(answers[name]);
  expect(step()).toBe(expected);
});

test("the inspector sees the part, its tag, its size and its plate in this order", async () => {
  const page = await openAt(answers.scan_waiting);
  const found = within(page.card(WAITING)).getAllByRole("heading", { level: 3 }).map((name) => name.closest("li")!.textContent);
  expect(found.map((text) => text.match(/^(The part|Tag beside it|Rough size|Data plate)/)?.[0])).toEqual([
    "The part", "Tag beside it", "Rough size", "Data plate"]);
  expect(found[1]).toMatch(/1856M94P01 \/ 00482/);
});

test("the camera offers a way back only where there are results, and no other way while it needs the certificate", async () => {
  await openAt(answers.scan_confirmed);
  expect([title(), button("Back to the results"), button(ONLY_THE_TAG), button(WITH_THE_PART)]).toEqual(["Scan the certificate", null, null, null]);
});

test("a certificate with another number is noticed after a scan of the part, too", async () => {
  const page = await openAt(answers.paper_confirmed);
  expect(page.card("Before you decide").textContent).toMatch(/different serial numbers\.Part tag00482Certificate00428/);
  expect(document.querySelector("#stage")!.textContent).toMatch(/^Next: Keep the part apart and ask the issuer/);
  await page.press("Scan the part again");
  expect([title(), button("Back to the results") !== null]).toEqual(["Scan the part", true]);
});

test("a staged object goes straight to visual review and can still receive a tag", async () => {
  const part = { ...answers.part_confirmed.part!, confirmed: null, raw: { ...answers.part_confirmed.part!.raw, ...NO_TAG } };
  const item = { ...answers.part_confirmed, stage: "awaiting_tag" as const, part: null, tag: null, staged: [part] };
  const page = await openAt(item, { confirmReview: async () => item });
  expect(button("Export visual report")).not.toBeNull();
  expect(button("Save review")).toBeNull();
  await page.press("Add tag");
  expect(title()).toBe("Scan the tag");
  await page.press("Back to part review");
  expect(button("Scan another part")).not.toBeNull();
  await page.press("Scan another part");
  expect(title()).toBe("Scan the part");
});
