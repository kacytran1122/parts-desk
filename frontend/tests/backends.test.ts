// The backends of both sites, when an answer is cut off on its way. A bad connection must never look like
// a server without a part model, and never like a photo that was read.
import { IDBFactory } from "fake-indexeddb";
import { expect, test, vi } from "vitest";
import { backend as browser } from "../src/backends/browser";
import { backend as server } from "../src/backends/server";

const CUT_OFF = "The answer from the server was cut off. Try again.";
const cutOff = () => new Response('{"part_photos": tr');

/** Answer the next requests with these, one after the other. */
function answerWith(...responses: Response[]) {
  return vi.spyOn(globalThis, "fetch").mockImplementation(async () => responses.shift()!);
}

test("a cut-off answer is an error, not a server without a part model", async () => {
  answerWith(cutOff(), Response.json({ mode: "open", part_photos: true }), Response.json({ mode: "open", part_photos: false }));
  await expect(server.whyNoPartPhotos()).rejects.toThrow(CUT_OFF);
  expect(await server.whyNoPartPhotos()).toBe("");
  expect(await server.whyNoPartPhotos()).toMatch(/no part model/);
});

test("a refusal keeps the server's own words, and there are words even when these do not arrive", async () => {
  answerWith(Response.json({ detail: "Too many requests." }, { status: 429 }), new Response('{"det', { status: 503 }));
  await expect(server.open()).rejects.toMatchObject({ message: "Too many requests.", status: 429 });
  await expect(server.open()).rejects.toMatchObject({ message: "That request was not accepted.", status: 503 });
});

test("the operator's token goes along with every request, pictures included", async () => {
  const sent = answerWith(Response.json({ id: "a" }), new Response("a picture"));
  server.signIn("secret");
  await server.confirm("a/b", "c1", { serial: "00777" });
  await server.crop("a/b", "c1", "serial_number");
  const [[confirmAt, confirm], [cropAt, crop]] = sent.mock.calls as [[string, RequestInit], [string, RequestInit]];
  expect(confirmAt).toBe("/api/inspections/a%2Fb/captures/c1/confirm");
  expect(confirm).toMatchObject({ method: "POST", body: '{"serial":"00777"}', cache: "no-store" });
  expect(cropAt).toBe("/api/inspections/a%2Fb/captures/c1/findings/serial_number");
  for (const { headers } of [confirm, crop]) expect(headers).toMatchObject({ Authorization: "Bearer secret" });
});

test("an uploaded photo is sent as a form, whose type only the browser can write", async () => {
  const sent = answerWith(Response.json({ id: "a" }));
  await server.upload("a", "tag", new Blob(["a photo"]));
  const [address, { body, headers }] = sent.mock.calls[0] as [string, RequestInit];
  expect(address).toBe("/api/inspections/a/uploads/tag");
  expect((body as FormData).get("photo")).toBeInstanceOf(Blob);
  expect(headers).not.toHaveProperty("Content-Type");
});

test("a picture or a report that is refused says which one", async () => {
  answerWith(new Response("", { status: 404 }), new Response("", { status: 503 }));
  await expect(server.crop("a", "c1")).rejects.toMatchObject({ message: "The evidence picture could not be loaded.", status: 404 });
  await expect(server.report("a")).rejects.toMatchObject({ message: "The report could not be exported.", status: 503 });
});

test("the public site never keeps a cut-off answer as a reading", async () => {
  vi.stubGlobal("indexedDB", new IDBFactory());
  vi.spyOn(globalThis, "fetch").mockImplementation(async (path) =>
    String(path).startsWith("/api/") ? cutOff() : new Response("a photo"));
  const { id } = await browser.open();
  await expect(browser.takeSample(id, "tag")).rejects.toThrow(CUT_OFF);
  const item = await browser.load(id);
  expect([item.stage, item.pending]).toEqual(["awaiting_tag", null]);
});

test("a lost connection is explained in our words, because every browser has its own", async () => {
  vi.stubGlobal("indexedDB", new IDBFactory());
  const { id } = await browser.open();
  vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("Load failed"));
  const requests = [server.open(), server.report("a"), browser.takeSample(id, "tag"), browser.upload(id, "tag", new Blob(["a photo"]))];
  for (const answer of await Promise.allSettled(requests)) {
    expect(answer).toMatchObject({ reason: { message: "The server cannot be reached. Check your connection, then try again." } });
  }
});

test("a file that is cut off on its way is an error in our words too", async () => {
  vi.stubGlobal("indexedDB", new IDBFactory());
  const { id } = await browser.open();
  const broken = () => Object.assign(new Response(), { blob: () => Promise.reject(new TypeError("network error")) });
  answerWith(broken(), broken());
  await expect(server.report("a")).rejects.toThrow(CUT_OFF);
  await expect(browser.takeSample(id, "tag")).rejects.toThrow(CUT_OFF);
});
