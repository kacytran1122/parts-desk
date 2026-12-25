// The camera comes first. How it starts, stops and fails, and what happens to its photos.
import { act, screen, within } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import { Refused } from "../src/backends/answer";
import type { Backend, Inspection } from "../src/backends/types";
import { connectCameras, shutter, turnPage } from "./camera";
import { answers, openWorksheet, photo, storage } from "./page";

const saved = () => storage(["parts-desk-2-case", "0123456789ab"]);
const title = () => screen.getByRole("heading", { name: /^Scan the/ }).textContent;
const button = (name: string) => screen.queryByRole("button", { name });
/** How the visitor came to the page: "navigate" by a link, "reload" by loading it again. */
const came = (type: string) =>
  vi.spyOn(performance, "getEntriesByType").mockReturnValue([{ type } as unknown as PerformanceEntry]);

/** The worksheet with a camera whose picture has arrived, and a server that reads every photo. */
async function openCamera(changes: Partial<Backend> = {}) {
  const camera = connectCameras();
  const upload = vi.fn<Backend["upload"]>(async (_, kind) => answers[`${kind}_waiting`]);
  const page = await openWorksheet({
    open: async () => answers.opened, load: async () => answers.opened, upload,
    confirm: async () => answers.tag_confirmed, retake: async () => answers.opened, ...changes,
  });
  await camera.showPicture();
  return { page, camera, upload };
}

test("the page opens with the camera on the back of the phone, and looks for the tag", async () => {
  const camera = connectCameras();
  await openWorksheet();
  expect(title()).toBe("Scan the tag");
  expect(camera.getUserMedia.mock.calls).toEqual([
    [{ video: { facingMode: "environment", width: { ideal: 2560 }, height: { ideal: 1920 } } }],
  ]);
  expect(shutter().getAttribute("aria-disabled"), "there is no picture yet").toBe("true");
  await camera.showPicture();
  expect(shutter().hasAttribute("aria-disabled")).toBe(false);
});

test("a press before the first picture sends nothing", async () => {
  connectCameras();
  const upload = vi.fn<Backend["upload"]>();
  const page = await openWorksheet({ upload });
  await page.press("Take a photo of the tag");
  expect(upload).not.toHaveBeenCalled();
});

test("one press sends the part of the picture that the inspector sees, and the first photo opens the inspection", async () => {
  const memory = storage();
  const { page, camera, upload } = await openCamera({ memory: () => memory });
  expect(memory.kept.size, "looking through the camera opens nothing").toBe(0);
  await page.press("Take a photo of the tag");
  expect(camera.drawn).toEqual([[0, 200, 1600, 800, 0, 0, 1600, 800]]);
  const [id, kind, shot] = upload.mock.calls[0]!;
  expect([id, kind, shot.type]).toEqual([answers.opened.id, "tag", "image/jpeg"]);
  expect([...memory.kept]).toEqual([["parts-desk-2-case", answers.opened.id]]);
  expect(page.value("Confirm tag reading", "Serial number")).toBe("00482");
});

test("after the tag, the camera looks for the certificate", async () => {
  const { page } = await openCamera();
  await page.press("Take a photo of the tag");
  await page.press("Confirm");
  expect(title()).toBe("Scan the certificate");
  expect(page.focus()).toBe("camera-title");
  expect(shutter().getAttribute("aria-label")).toBe("Take a photo of the certificate");
});

test("the camera is on only while its picture is on the page", async () => {
  const { page, camera } = await openCamera();
  expect(camera.running.size).toBe(1);
  await page.press("Take a photo of the tag");
  expect([camera.running.size, button("Take a photo of the tag")], "a reading waits").toEqual([0, null]);
  await page.press("Retake");
  expect(camera.running.size).toBe(1);
  await turnPage("hidden");
  expect(camera.running.size, "another page is in front").toBe(0);
  await turnPage("visible");
  expect(camera.running.size).toBe(1);
});

test("a camera that starts after the page has gone on is switched off at once", async () => {
  const camera = connectCameras();
  const asking = Promise.withResolvers<void>();
  camera.getUserMedia.mockImplementationOnce(async (wishes) => {
    await asking.promise; // the browser asks whether the page may use the camera
    return camera.start(wishes);
  });
  await openWorksheet();
  await turnPage("hidden");
  await act(async () => asking.resolve());
  expect(camera.running.size).toBe(0);
});

test.each([
  ["NotAllowedError", "The camera is blocked"], ["NotFoundError", "No camera found"], ["NotReadableError", "The camera does not answer"],
])("after %s the page says what to do, and still takes a file", async (refusal, problem) => {
  const camera = connectCameras(["Back Camera"], refusal);
  const page = await openWorksheet();
  expect(screen.getByRole("alert").textContent).toContain(problem);
  expect(button("Take a photo of the tag"), "a button that cannot work is not shown").toBeNull();
  camera.problem.name = "";
  await page.press("Try again");
  expect(page.focus(), "the button is gone, so the keyboard goes on at the title").toBe("camera-title");
  await camera.showPicture();
  expect(screen.queryByRole("alert")).toBeNull();
  expect(shutter()).toBeDefined();
  camera.problem.name = refusal;
  await turnPage("hidden");
  await turnPage("visible");
  await page.choose(photo({ part: "1856M94P01", serial: "00482" }));
  expect(page.value("Confirm tag reading", "Serial number")).toBe("00482");
});

test("where a browser has no live camera, a file does the same", async () => {
  const page = await openWorksheet();
  expect(screen.getByRole("alert").textContent).toMatch(/No live camera here.*https/);
  await page.choose(photo({ part: "1856M94P01", serial: "00482" }));
  expect(page.value("Confirm tag reading", "Serial number")).toBe("00482");
});

test("a camera that is unplugged is reported", async () => {
  const { camera } = await openCamera();
  await act(async () => { for (const track of camera.running) track.dispatchEvent(new Event("ended")); });
  expect(screen.getByRole("alert").textContent).toContain("The camera has stopped");
});

test("with several cameras, the inspector chooses, and the choice stays for the next photo", async () => {
  const camera = connectCameras(["FaceTime HD Camera", "Phone"]);
  const page = await openWorksheet({ upload: async () => answers.tag_waiting, retake: async () => answers.opened });
  await camera.showPicture();
  const choice = () => screen.getByLabelText<HTMLSelectElement>("Camera");
  expect([choice().value, ...Array.from(choice().options, ({ text }) => text)]).toEqual(["camera-0", "FaceTime HD Camera", "Phone"]);
  await page.user.selectOptions(choice(), "Phone");
  await camera.showPicture();
  expect([camera.getUserMedia.mock.lastCall![0].video.deviceId, camera.running.size]).toEqual([{ exact: "camera-1" }, 1]);
  await page.press("Take a photo of the tag");
  await page.press("Retake");
  expect(camera.getUserMedia.mock.lastCall![0].video.deviceId).toEqual({ exact: "camera-1" });
});

test("a chosen camera that does not start keeps nobody from going back to the other one", async () => {
  const camera = connectCameras(["FaceTime HD Camera", "Phone"]);
  camera.getUserMedia.mockImplementation(async (wishes) => {
    if (wishes.video.deviceId?.exact === "camera-1") throw new DOMException("The browser's own words", "NotReadableError");
    return camera.start(wishes);
  });
  const page = await openWorksheet();
  await camera.showPicture();
  const choice = () => screen.getByLabelText<HTMLSelectElement>("Camera");
  await page.user.selectOptions(choice(), "Phone");
  expect(screen.getByRole("alert").textContent).toContain("The camera does not answer");
  expect(choice().value, "the page names the camera that does not answer").toBe("camera-1");
  await page.user.selectOptions(choice(), "FaceTime HD Camera");
  await camera.showPicture();
  expect([screen.queryByRole("alert"), camera.running.size]).toEqual([null, 1]);
});

test("after a chosen camera was unplugged, trying again finds the one that is left", async () => {
  const camera = connectCameras(["FaceTime HD Camera", "Phone"]);
  const page = await openWorksheet();
  await camera.showPicture();
  await page.user.selectOptions(screen.getByLabelText("Camera"), "Phone");
  await camera.showPicture();
  camera.getUserMedia.mockImplementation(async (wishes) => {
    if (wishes.video.deviceId) throw new DOMException("The browser's own words", "OverconstrainedError");
    return camera.start(wishes);
  });
  const [unplugged] = camera.running;
  camera.running.clear();
  await act(async () => void unplugged!.dispatchEvent(new Event("ended")));
  await page.press("Try again");
  expect(screen.getByRole("alert").textContent).toContain("No camera found");
  await page.press("Try again");
  await camera.showPicture();
  expect([screen.queryByRole("alert"), camera.running.size]).toEqual([null, 1]);
});

test("with one camera there is nothing to choose", async () => {
  await openCamera();
  expect(screen.queryByLabelText("Camera")).toBeNull();
});

test("a photo that cannot be read leaves the camera running, and the advice stands beside its picture", async () => {
  const advice = "No readable training QR. Show the full code, closer to the camera.";
  const open = vi.fn<Backend["open"]>(async () => answers.opened);
  const { page, camera } = await openCamera({ open, upload: async () => { throw new Refused(advice, 422); } });
  await page.press("Take a photo of the tag");
  await page.press("Take a photo of the tag");
  expect(page.status()).toBe(advice);
  expect(within(page.card("Scan the tag")).getByText(advice)).toBeDefined();
  expect([camera.running.size, camera.getUserMedia.mock.calls.length]).toEqual([1, 1]);
  expect(open, "both photos belong to one inspection").toHaveBeenCalledOnce();
});

test("before there are results, the camera offers no way back to them", async () => {
  const { page } = await openCamera();
  await page.press("Take a photo of the tag");
  await page.press("Retake");
  expect([title(), button("Back to the results")]).toEqual(["Scan the tag", null]);
});

test("a certificate that another tab confirms ends the search for it, also after a retake", async () => {
  const load = vi.fn<Backend["load"]>(async () => answers.tag_confirmed);
  const { page } = await openCamera({ load, memory: saved, retake: async () => ({ ...answers.tag_confirmed, last_seq: 5 }) });
  await page.press("Take a photo of the certificate");
  await page.press("Retake");
  load.mockResolvedValue({ ...answers.certificate_confirmed, last_seq: 7 });
  await turnPage("visible");
  expect(page.value("Certificate", "Serial number")).toBe("00428");
  expect(screen.queryByRole("region", { name: "Scan the certificate" })).toBeNull();
});

test("a problem with the results is reported where they are, not in the camera above them", async () => {
  const lost = "The report could not be loaded.";
  const page = await openWorksheet({
    load: async () => answers.certificate_confirmed, memory: saved, report: async () => { throw new Error(lost); },
  });
  await page.press("Scan the certificate again");
  await page.press("Export evidence report");
  expect([page.status(), screen.getByRole("status").className]).toEqual([lost, "status"]);
  expect(within(page.card("Scan the certificate")).queryByText(lost)).toBeNull();
});

test("a camera picture that the browser cannot save is reported", async () => {
  const { page, camera, upload } = await openCamera();
  camera.toBlob.mockImplementationOnce((done) => done(null));
  await page.press("Take a photo of the tag");
  expect(page.status()).toBe("The photo could not be taken. Try again.");
  expect(upload).not.toHaveBeenCalled();
});

test("the page shows the photo while it is read, and then beside its own reading only", async () => {
  const reading = Promise.withResolvers<Inspection>();
  const freed = vi.spyOn(URL, "revokeObjectURL");
  const { page } = await openCamera({ upload: () => reading.promise });
  await page.press("Take a photo of the tag");
  const shown = page.card("Scan the tag").querySelector("img")!.src;
  expect(shown).toMatch(/^blob:/);
  await act(async () => reading.resolve(answers.tag_waiting));
  const beside = () => screen.queryByRole<HTMLImageElement>("img", { name: "The tag that was read" });
  expect(beside()?.src).toBe(shown);
  expect(freed).not.toHaveBeenCalled();
  await page.press("Retake");
  expect([beside(), freed.mock.calls]).toEqual([null, [[shown]]]);
});

test("a photo never stands beside a reading that came from somewhere else", async () => {
  const newer = { ...answers.tag_waiting, last_seq: 99, pending: { ...answers.tag_waiting.pending!, id: "from-another-tab" } };
  const { page } = await openCamera({ load: async () => newer });
  await page.press("Take a photo of the tag");
  await turnPage("visible");
  expect(page.value("Confirm tag reading", "Serial number")).toBe("00482");
  expect(screen.queryByRole("img", { name: "The tag that was read" })).toBeNull();
});

test("two presses send one photo", async () => {
  const reading = Promise.withResolvers<Inspection>();
  const upload = vi.fn<Backend["upload"]>(() => reading.promise);
  const { page } = await openCamera({ upload });
  await page.press("Take a photo of the tag");
  await page.press("Take a photo of the tag");
  await act(async () => reading.resolve(answers.tag_waiting));
  expect(upload).toHaveBeenCalledOnce();
});

test("a link leads to the camera, and the finished inspection is one press away", async () => {
  came("navigate");
  const camera = connectCameras();
  const page = await openWorksheet({ load: async () => answers.certificate_confirmed, memory: saved });
  expect([title(), camera.running.size]).toEqual(["Scan the tag", 1]);
  await page.press("Open the last inspection");
  expect(page.value("Certificate", "Serial number")).toBe("00428");
  expect([page.focus(), camera.running.size, button("Open the last inspection")]).toEqual(["review", 0, null]);
});

test("a photo that cannot be read does not cost the finished inspection", async () => {
  came("navigate");
  const memory = saved();
  const fresh = { ...answers.opened, id: "a-new-one" };
  const upload = vi.fn<Backend["upload"]>().mockRejectedValueOnce(new Refused("No readable training QR.", 422));
  const { page } = await openCamera({
    memory: () => memory, upload, open: async () => fresh, load: async (id) => (id === fresh.id ? fresh : answers.certificate_confirmed),
  });
  await page.press("Take a photo of the tag");
  expect([button("Open the last inspection") !== null, ...memory.kept.values()]).toEqual([true, "0123456789ab"]);
  await page.press("New inspection");
  expect([button("Open the last inspection") !== null, ...memory.kept.values()]).toEqual([true, "0123456789ab"]);
  upload.mockResolvedValue({ ...answers.tag_waiting, id: fresh.id });
  await page.press("Take a photo of the tag");
  expect([button("Open the last inspection"), ...memory.kept.values()], "the new one has its first reading").toEqual([null, "a-new-one"]);
});

test("an inspection that waits for a photo goes on where it was, also after a link", async () => {
  came("navigate");
  connectCameras();
  await openWorksheet({ load: async () => answers.tag_confirmed, memory: saved });
  expect(title()).toBe("Scan the certificate");
});

test("a reload shows the finished inspection again, and the camera stays off", async () => {
  came("reload");
  const camera = connectCameras();
  const page = await openWorksheet({ load: async () => answers.certificate_confirmed, memory: saved });
  expect(page.value("Certificate", "Serial number")).toBe("00428");
  expect(camera.getUserMedia).not.toHaveBeenCalled();
});

test("a new inspection starts with the camera at once, and forgets the old one", async () => {
  const camera = connectCameras();
  const memory = saved();
  const page = await openWorksheet({ load: async () => answers.certificate_confirmed, memory: () => memory });
  await page.press("New inspection");
  expect([title(), page.focus(), camera.running.size, memory.kept.size]).toEqual(["Scan the tag", "camera-title", 1, 0]);
  expect(screen.queryByRole("region", { name: "Certificate" })).toBeNull();
});
