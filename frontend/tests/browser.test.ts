// The public site keeps its cases in the visitor's browser. Here it has a complete database, in memory.
import { forceCloseDatabase, IDBFactory } from "fake-indexeddb";
import { createHash } from "node:crypto";
import { beforeEach, expect, test, vi } from "vitest";
import type { Backend } from "../src/backends/types";

const TAG = { part: "1856M94P01", serial: "00482", digest: "a".repeat(64) };
const PICTURE = "the issuer's section";
const CERTIFICATE = { ...TAG, status: "missing", reason: "The section is missing.", footer: btoa(PICTURE) };
const photo = (bytes = 7) => new Blob([new Uint8Array(bytes)]);

let site: Backend;

/** Open the page again. Only the browser's database is still the same. */
async function reload() {
  vi.resetModules();
  site = (await import("../src/backends/browser")).backend;
}

/** What the server says about every photo. The training photos themselves always arrive. */
const answerWith = (answer: object, status = 200) =>
  vi.spyOn(globalThis, "fetch").mockImplementation(async (path) =>
    String(path).startsWith("/api/") ? Response.json(answer, { status }) : new Response("a photo"));

async function openWithTag() {
  answerWith(TAG);
  const { id } = await site.open();
  return { id, waiting: await site.takeSample(id, "tag") };
}

beforeEach(async () => {
  vi.stubGlobal("indexedDB", new IDBFactory());
  await reload();
});

test("every step is still there after the page was closed", async () => {
  const { id, waiting } = await openWithTag();
  await reload();
  expect(await site.load(id)).toEqual(waiting);
  await site.confirm(id, waiting.pending!.id, { serial: "00777" });
  await reload();
  const { stage, tag, pending } = await site.load(id);
  expect([stage, tag?.confirmed?.serial, pending]).toEqual(["awaiting_certificate", "00777", null]);
});

test("a photo that cannot be read is noted in the history, and nothing else changes", async () => {
  answerWith({ detail: "No training QR was found." }, 422);
  const { id } = await site.open();
  await expect(site.upload(id, "tag", photo())).rejects.toThrow("No training QR was found.");
  const { stage, pending, events } = await site.load(id);
  expect([stage, pending]).toEqual(["awaiting_tag", null]);
  expect(events.at(-1)).toMatchObject({ type: "capture_unreadable", detail: "Inspector upload: No training QR was found." });
});

test("a busy server says nothing about the photo, so the history stays as it is", async () => {
  answerWith({ detail: "Too many requests." }, 429);
  const opened = await site.open();
  await expect(site.takeSample(opened.id, "tag")).rejects.toThrow("Too many requests.");
  expect(await site.load(opened.id)).toEqual(opened);
});

test("a refused correction changes nothing", async () => {
  const { id, waiting } = await openWithTag();
  await expect(site.confirm(id, waiting.pending!.id, { serial: "not valid" })).rejects.toThrow(/only letters, digits/);
  expect(await site.load(id)).toEqual(waiting);
});

test("two tabs cannot mix their changes", async () => {
  const { id, waiting } = await openWithTag();
  const otherTab = site;
  await reload();
  const answers = await Promise.allSettled([site.confirm(id, waiting.pending!.id, {}), otherTab.retake(id, waiting.pending!.id)]);
  expect(answers.map(({ status }) => status).toSorted()).toEqual(["fulfilled", "rejected"]);
  expect((await site.load(id)).last_seq).toBe(waiting.last_seq + 1);
});

test("the evidence picture stays with its photo, and is gone once the photo is rejected", async () => {
  const { id, waiting } = await openWithTag();
  await site.confirm(id, waiting.pending!.id, {});
  answerWith(CERTIFICATE);
  const { pending } = await site.takeSample(id, "missing");
  expect(pending).toMatchObject({ has_crop: true, crop_sha256: createHash("sha256").update(PICTURE).digest("hex") });
  await reload();
  const picture = await site.crop(id, pending!.id);
  expect([picture.type, picture.size, await textOf(picture)]).toEqual(["image/png", PICTURE.length, PICTURE]);
  await site.retake(id, pending!.id);
  await expect(site.crop(id, pending!.id)).rejects.toThrow("The evidence picture is no longer kept.");
});

test("a photo that is too large never leaves the browser", async () => {
  const sent = answerWith(TAG);
  const { id } = await site.open();
  const limit = 12 * 1024 * 1024;
  await expect(site.upload(id, "tag", photo(limit + 1))).rejects.toThrow("Use a photo under 12 MB.");
  expect(sent).not.toHaveBeenCalled();
  expect((await site.upload(id, "tag", photo(limit))).stage).toBe("confirming_tag");
});

test("a photo that the case cannot use now is refused before it is sent", async () => {
  const sent = answerWith(CERTIFICATE);
  const { id } = await site.open();
  await expect(site.upload(id, "certificate", photo())).rejects.toThrow(/A certificate capture is not expected/);
  expect(sent).not.toHaveBeenCalled();
});

test("photos of the part are not checked here, and the reason is the same before and after trying", async () => {
  const { id } = await site.open();
  const reason = await site.whyNoPartPhotos();
  expect(reason).toMatch(/checks only the papers/);
  await expect(site.upload(id, "part", photo())).rejects.toThrow(reason);
});

test("a case that is not in this browser is not found, so that the worksheet can forget it", async () => {
  await expect(site.load("0123456789ab")).rejects.toMatchObject({ message: "This inspection is not in this browser.", status: 404 });
});

test("a browser that saves nothing says so, and works as soon as it is allowed to", async () => {
  const allowed = indexedDB;
  vi.stubGlobal("indexedDB", { open: () => { throw new DOMException("Not allowed.", "SecurityError"); } });
  await expect(site.open()).rejects.toThrow("This browser is not saving cases. Allow site storage, then start a new inspection.");
  vi.stubGlobal("indexedDB", allowed);
  expect((await site.open()).stage).toBe("awaiting_tag");
});

test("the case goes on when the browser has closed its database in between", async () => {
  const opening = vi.spyOn(indexedDB, "open");
  const opened = await site.open();
  const { result: database } = opening.mock.results[0]!.value as IDBOpenDBRequest;
  forceCloseDatabase(database as never); // its type declaration asks for the class instead
  expect(await site.load(opened.id)).toEqual(opened);
});

test("the report is the whole case, with the time of its export", async () => {
  const { id, waiting } = await openWithTag();
  expect(JSON.parse(await textOf(await site.report(id)))).toEqual({ ...waiting, exported_at: expect.any(Number) });
});

/** The simulated browser's files cannot be read as text directly. */
function textOf(file: Blob): Promise<string> {
  return new Promise((resolve) => {
    const reader = new FileReader();
    reader.addEventListener("load", () => resolve(String(reader.result)));
    reader.readAsText(file);
  });
}
