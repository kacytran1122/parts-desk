// What the server plans, remembers and doubts, and how the worksheet shows that. The answers are the real server's.
import { screen, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { Refused } from "../src/backends/answer";
import type { Backend, Inspection } from "../src/backends/types";
import { answers, openWorksheet, storage } from "./page";

const openAt = (inspection: Inspection, changes: Partial<Backend> = {}) => openWorksheet({
  load: async () => inspection, memory: () => storage(["parts-desk-2-case", inspection.id]), whyNoPartPhotos: async () => "",
  crop: async () => new Blob([]), ...changes,
});
const stage = () => document.querySelector("#stage")!.textContent;
const plan = () => document.querySelector<HTMLDetailsElement>("#plan")!;
const ADVICE = "Lay it flat.";
const button = (name: string) => screen.queryByRole("button", { name });

afterEach(() => void vi.unstubAllEnvs());

test("the results say what comes next, and why", async () => {
  await openAt(answers.certificate_confirmed);
  expect(stage()).toMatch(/^Next: Photograph the part with its tag\. The papers do not fit/);
});

test("the whole plan is one press away: what is done, what comes next, and what is left", async () => {
  await openAt(answers.certificate_confirmed);
  expect(plan().open).toBe(false);
  expect(within(plan()).getByText("Plan: 3 of 6 steps done").tagName).toBe("SUMMARY");
  const steps = [...plan().querySelectorAll("li")].map((step) => step.textContent);
  expect(steps[0]).toMatch(/^Done: Photograph the part tag/);
  expect(steps[3]).toMatch(/^Next: Photograph the part/);
  expect(steps.at(-1)).toMatch(/^Later: Decide.*An inspector/);
});

test("when the next step is a photo, the loud button opens the camera for it", async () => {
  const page = await openAt(answers.certificate_confirmed);
  expect([button("Open the camera")!.className, button("New inspection")!.className]).toEqual(["cta", "cta-quiet"]);
  await page.press("Open the camera");
  expect(screen.getByRole("heading", { name: "Scan the part" }).id).toBe(page.focus());
});

test("when no photo is needed, the loud button starts a new inspection", async () => {
  await openAt(answers.part_confirmed);
  expect(stage()).toMatch(/^Next: Keep the part apart and ask the issuer\./);
  expect([button("Open the camera"), button("New inspection")!.className]).toEqual([null, "cta"]);
});

test("a closed inspection has no next step", async () => {
  const { plan: before } = answers.part_confirmed;
  const tasks = before!.tasks.map((task) => ({ ...task, status: task.status === "next" ? "open" as const : task.status }));
  await openAt({ ...answers.part_confirmed, stage: "closed", plan: { ...before!, tasks } });
  expect(stage()).toBe("Closed");
});

test("where no plan is made, the results say how far the inspection is", async () => {
  const page = await openWorksheet();
  await page.press("Training photo");
  await page.press("Confirm");
  await page.pick("Matching serial · section present");
  await page.press("Confirm");
  expect(stage()).toBe("Ready for inspector review");
  expect(document.querySelector("#plan")).toBeNull();
});

test("a question tells which official source is behind it", async () => {
  const page = await openAt(answers.certificate_confirmed);
  const [first] = within(page.card("Before you decide")).getAllByText("A critical part has its own serial number");
  const source = within(first!.closest("details")!).getByRole<HTMLAnchorElement>("link", { name: "14 CFR 45.15(c)" });
  expect(source.href).toMatch(/^https:\/\/www\.ecfr\.gov\//);
  expect([source.target, source.rel]).toEqual(["_blank", "noopener noreferrer"]);
});

const EVENING = 1_798_156_800; // midnight in Greenwich is still the evening before in Chicago
const { judge, ...confirmed } = answers.certificate_confirmed;
const backAgain: Inspection = {
  ...confirmed, seen_before: [{ id: "an-older-one", opened_at: EVENING, review_status: "checks_recorded" }],
  judge: { ...judge!, open_questions: [{ subject: "seen_before", statement: "It was here before.", sides: [], reference: null }] },
};

test("an earlier inspection of the same part has the date of the reader's own clock", async () => {
  vi.stubEnv("TZ", "America/Chicago");
  const page = await openAt(backAgain);
  const time = page.card("Before you decide").querySelector("time")!;
  expect(time.textContent).toMatch(/^Dec 24, 2026, 6:00\sPM$/);
  expect(time.dateTime).toBe("2026-12-25T00:00:00.000Z");
});

test("the earlier inspection opens with one press, and one more leads back", async () => {
  const memory = storage(["parts-desk-2-case", backAgain.id]);
  const older = { ...answers.part_confirmed, id: "an-older-one" };
  const page = await openAt(backAgain, { memory: () => memory, load: async (id) => (id === older.id ? older : backAgain) });
  await page.press("Open case an-older-one");
  expect([screen.queryByText("Case an-older-one") !== null, page.focus()]).toEqual([true, "review"]);
  await page.press(`Back to case ${backAgain.id}`);
  expect([screen.queryByText("Case an-older-one"), page.focus()]).toEqual([null, "review"]);
  expect([...memory.kept.values()], "a reload opens the inspection that the inspector works on").toEqual([backAgain.id]);
});

test("an earlier inspection opens at a photo that still waits there", async () => {
  const older = { ...answers.part_waiting, id: "an-older-one" };
  const page = await openAt(backAgain, { load: async (id) => (id === older.id ? older : backAgain) });
  await page.press("Open case an-older-one");
  expect([page.card("Confirm part photo").contains(document.activeElement), button("Take a photo of the part")]).toEqual([true, null]);
});

test("a photo for an earlier inspection leaves the one on the desk where it is", async () => {
  const memory = storage(["parts-desk-2-case", backAgain.id]);
  const older = { ...answers.certificate_confirmed, id: "an-older-one" };
  const page = await openAt(backAgain, {
    memory: () => memory, load: async (id) => (id === older.id ? older : backAgain),
    upload: async (id) => ({ ...answers.part_waiting, id }),
  });
  await page.press("Open case an-older-one");
  await page.press("Open the camera");
  await page.choose();
  expect(page.card("Confirm part photo")).not.toBeNull();
  expect([...memory.kept.values()]).toEqual([backAgain.id]);
  await page.press(`Back to case ${backAgain.id}`);
  expect([screen.queryByText("Case an-older-one"), screen.queryByText(`Case ${backAgain.id}`) !== null]).toEqual([null, true]);
});

test("the camera that was opened for an earlier inspection does not stay open on the way back", async () => {
  const older = { ...answers.certificate_confirmed, id: "an-older-one" };
  const page = await openAt(backAgain, { load: async (id) => (id === older.id ? older : backAgain) });
  await page.press("Open case an-older-one");
  await page.press("Open the camera");
  expect(screen.queryByRole("heading", { name: "Scan the part" })).not.toBeNull();
  await page.press(`Back to case ${backAgain.id}`);
  expect([screen.queryByRole("heading", { name: "Scan the part" }), page.focus()]).toEqual([null, "review"]);
});

test("an earlier inspection that cannot be loaded leaves the page as it is", async () => {
  const page = await openAt(backAgain, {
    load: async (id) => { if (id !== backAgain.id) throw new Refused("Inspection was not found.", 404); return backAgain; },
  });
  await page.press("Open case an-older-one");
  expect(page.status()).toBe("Inspection was not found.");
  expect(screen.queryByText(`Case ${backAgain.id}`)).not.toBeNull();
});

test("a hint stands beside its number before the inspector confirms it", async () => {
  const text = "A second reading gave 00482. Compare every character with the paper.";
  const page = await openAt({ ...answers.certificate_waiting, hints: [{ subject: "serial_number", text }] });
  const card = within(page.card("Confirm certificate reading"));
  expect(card.getByText(text).closest("div")!.textContent).toMatch(/^Serial number/);
  expect(card.getAllByText(/Compare every character/)).toHaveLength(1);
});

test("when photos fail again and again, the message says what to do differently", async () => {
  const { plan: usual } = answers.opened;
  const later: Inspection = { ...answers.opened, plan: { ...usual!, advice: ADVICE } };
  let photos = 0;
  const page = await openWorksheet({
    whyNoPartPhotos: async () => "", open: async () => answers.opened, load: async () => (photos > 1 ? later : answers.opened),
    upload: async () => { photos += 1; throw new Refused("No QR code was found.", 422); },
  });
  await page.choose();
  expect(page.status()).toBe("No QR code was found.");
  await page.choose();
  expect(page.status()).toBe(`No QR code was found. ${ADVICE}`);
});

test("advice about the part never follows a photo of something else", async () => {
  const { plan: usual } = answers.certificate_confirmed;
  const tired: Inspection = { ...answers.certificate_confirmed, plan: { ...usual!, advice: ADVICE } };
  const page = await openAt(tired, { upload: async () => { throw new Refused("Too blurry.", 422); } });
  await page.press("Scan the certificate again");
  await page.choose();
  expect(page.status()).toBe("Too blurry.");
  await page.press("Open the camera");
  await page.choose();
  expect(page.status()).toBe(`Too blurry. ${ADVICE}`);
});

test("a certificate that cannot be used again and again gets the same advice", async () => {
  const { plan: usual } = answers.tag_confirmed;
  const attempt = { ...answers.certificate_waiting.pending!, id: "cut", visibility: "retake", reason: "Show all four corners." };
  const page = await openAt(answers.tag_confirmed, {
    upload: async () => ({ ...answers.tag_confirmed, latest_certificate_attempt: attempt, plan: { ...usual!, advice: ADVICE } }),
  });
  await page.choose();
  expect(page.status()).toBe(`That photo cannot be used. Show all four corners. ${ADVICE}`);
  expect(screen.getByRole("heading", { name: "Scan the certificate" })).toBeTruthy();
});
