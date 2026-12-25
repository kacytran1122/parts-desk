// The part photo, the pictures behind each reading and the judge's list, with the real server's answers.
import { act, screen, within } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import type { Backend } from "../src/backends/types";
import { answers, openWorksheet, storage } from "./page";

const LOST = /could not be loaded/;

/** A worksheet whose server checks parts. It opens at the given step of the recorded inspection. */
async function openAt(step: keyof typeof answers, changes: Partial<Backend> = {}) {
  const asked: string[] = [];
  const page = await openWorksheet({
    load: async () => answers[step], memory: () => storage(["parts-desk-2-case", answers[step].id]), whyNoPartPhotos: async () => "",
    takeSample: async (_, name) => answers[name === "part" ? "part_waiting" : "certificate_waiting"],
    upload: async (_, kind) => answers[`${kind}_waiting`],
    confirm: async () => answers.part_confirmed, retake: async () => answers.certificate_confirmed,
    crop: async (_, _capture, subject) => { asked.push(subject ?? "main"); return new Blob([]); },
    ...changes,
  });
  return {
    ...page, asked,
    /** Open the camera for the part, and take the training photo of it. */
    samplePart: async (opener = "Scan the part") => {
      await page.press(opener);
      await page.press("Training photo");
    },
  };
}

type Page = Awaited<ReturnType<typeof openAt>>;
const WAITING = "Confirm part photo";
const PART = "Photo of the part";
const button = (name: string) => screen.getByRole<HTMLButtonElement>("button", { name });
const proofs = (page: Page, name: string) =>
  within(page.card(name)).getAllByRole("heading", { level: 3 }).map((title) => title.closest("li")!);
const texts = (elements: Element[]) => elements.map((element) => element.textContent);
const marks = (element: Element) => texts([...element.querySelectorAll("mark")]);
const pictureIn = (element: Element) => element.querySelector("img")!;
const listed = (page: Page, title: string) =>
  [...within(page.card("Before you decide")).getByRole("heading", { name: title }).parentElement!.querySelectorAll("li")];

test.each(["opened", "tag_confirmed"] as const)("the part comes after the papers: %s", async (step) => {
  await openAt(step);
  expect(screen.queryByRole("button", { name: "Scan the part" })).toBeNull();
});

test("with both papers confirmed, a card says how to photograph the part, and opens the camera for it", async () => {
  const page = await openAt("certificate_confirmed");
  expect(page.card(PART).textContent).toMatch(/Lay the tag flat beside the part/);
  expect(page.card(PART).querySelector("svg")).not.toBeNull();
  await page.press("Scan the part");
  expect(page.card("Scan the part").textContent).toMatch(/Lay the tag flat beside it/);
  expect(page.focus()).toBe("camera-title");
  await page.press("Back to the results");
  expect(screen.queryByRole("region", { name: "Scan the part" })).toBeNull();
  expect(page.focus()).toBe("review");
});

test("a closed inspection offers no camera, even when it was open for the part", async () => {
  const page = await openAt("certificate_confirmed", { close: async () => ({ ...answers.certificate_confirmed, stage: "closed" }) });
  await page.press("Scan the part");
  await page.press("Close inspection");
  expect(screen.queryAllByRole("button", { name: /^Scan/ })).toEqual([]);
  expect(screen.queryByRole("region", { name: "Scan the part" })).toBeNull();
});

test("where part photos cannot be checked, the page says why and offers none", async () => {
  await openAt("certificate_confirmed", { whyNoPartPhotos: async () => "This server has no part model." });
  expect(screen.getByText("This server has no part model.")).toBeDefined();
  expect(screen.queryByRole("region", { name: PART })).toBeNull();
});

test("a part photo stays on the page when the server has lost its part model, but no new one is offered", async () => {
  const page = await openAt("part_confirmed", { whyNoPartPhotos: async () => "This server has no part model." });
  expect(proofs(page, PART).length).toBeGreaterThan(0);
  expect(screen.queryByRole("button", { name: /^Scan the part/ })).toBeNull();
});

test("the inspector sees every picture of the part photo before confirming it", async () => {
  const page = await openAt("certificate_confirmed");
  await page.samplePart();
  const [part, plate, tag, size] = texts(proofs(page, WAITING));
  expect(part).toMatch(/metal cylinder.*The name is only a hint\..*YOLOE-26, score 60%/);
  expect(plate).toMatch(/Data plate.*Its text was not read\./);
  expect(tag).toMatch(/1856M94P01 \/ 00482/);
  expect(size).toMatch(/48 × 48 × 36 mm.*rough estimate.*QR code as a ruler/);
  for (const subject of ["part", "data_plate", "part_tag", "size"]) {
    expect(page.asked.filter((name) => name === subject), subject).toHaveLength(1);
  }
  expect(page.card(WAITING).textContent).toMatch(/You confirm the photo, not the part/);
  expect(page.card(WAITING).querySelectorAll("dl, input"), "a part photo has nothing to correct").toHaveLength(0);
});

test("a confirmed part photo keeps its pictures, and they are not loaded again", async () => {
  const page = await openAt("certificate_confirmed");
  const ofTheCertificate = button("Enlarge: Issuer's section");
  await page.press("Scan the part");
  await page.choose();
  expect(button("Enlarge: Issuer's section"), "a picture that stays is not built again, so it keeps the focus").toBe(ofTheCertificate);
  const waiting = proofs(page, WAITING);
  const shown = [texts(waiting), waiting.map((card) => pictureIn(card).src), page.asked.length];
  await page.press("Confirm");
  const kept = proofs(page, PART);
  expect([texts(kept), kept.map((card) => pictureIn(card).src), page.asked.length]).toEqual(shown);
  expect(screen.queryByRole("region", { name: WAITING })).toBeNull();
  expect(page.card(PART).textContent).toMatch(/Training fixture · confirmed/);
});

test("a certificate's values stand beside the strips of the photo they were read from", async () => {
  const page = await openAt("tag_confirmed");
  await page.pick("Different serial");
  expect(page.value("Confirm certificate reading", "Serial number")).toBe("00428");
  for (const name of ["Part number", "Serial number"]) {
    expect(button(`Enlarge: ${name}`).parentElement?.textContent).toMatch(/RapidOCR, score \d\d%/);
  }
  expect(page.asked).toEqual(expect.arrayContaining(["part_number", "serial_number"]));
  expect(page.correction("Serial number").value).toBe("");
  expect(within(page.card("Confirm certificate reading")).queryAllByRole("listitem")).toEqual([]);
});

test("the judge's list shows both sides and marks only the digits that differ", async () => {
  const page = await openAt("certificate_confirmed");
  expect(page.card("Before you decide").textContent).toMatch(/1 disagreement and 1 open question/);
  const [point] = listed(page, "Does not fit");
  expect(point!.textContent).toMatch(/different serial numbers\.Part tag00482Certificate00428A critical part has/);
  expect(marks(point!)).toEqual(["82", "28"]);
  expect(listed(page, "Still open")[0]!.textContent).toMatch(/No photo of the part itself is confirmed/);
});

test("names are never compared letter by letter, even when they are equally long", async () => {
  const page = await openAt("part_confirmed");
  expect(listed(page, "Still open")[0]!.textContent).toMatch(/CertificateBUSHING SHRD\(IGV\)Detectormetal cylinderBlock 7 was too short/);
  const judge = answers.part_confirmed.judge!;
  const [first] = judge.open_questions;
  const sides = first!.sides.map((side, place) => ({ ...side, value: place ? "WASHERS" : "BUSHING" }));
  const equallyLong = { ...answers.part_confirmed, id: "another", judge: { ...judge, open_questions: [{ ...first!, sides }] } };
  document.body.replaceChildren();
  const other = await openAt("part_confirmed", { load: async () => equallyLong });
  const [question] = listed(other, "Still open");
  expect(question!.textContent).toMatch(/BUSHING.*WASHERS/);
  expect(marks(question!)).toEqual([]);
});

test("after the part photo comes the judge's list, and after a retake the camera again", async () => {
  const page = await openAt("certificate_confirmed");
  await page.samplePart();
  await page.press("Retake");
  expect(page.focus()).toBe("camera-title");
  await page.press("Training photo");
  await page.press("Confirm");
  expect(page.focus()).toBe("judge-title");
});

test("the pictures of a photo are freed when it leaves the page, and only then", async () => {
  const freed = vi.spyOn(URL, "revokeObjectURL");
  const page = await openAt("certificate_confirmed");
  await page.samplePart();
  expect(freed).not.toHaveBeenCalled();
  const ofThePart = proofs(page, WAITING).map((card) => pictureIn(card).src);
  await page.press("Retake");
  expect(ofThePart).toHaveLength(4);
  expect(freed.mock.calls.flat().toSorted()).toEqual(ofThePart.toSorted());
  expect(pictureIn(button("Enlarge: Issuer's section")).src, "the certificate's picture is still in use").toMatch(/^blob:/);
});

test("a picture that arrives late never stands beside a newer photo", async () => {
  const late = Promise.withResolvers<Blob>();
  const newer = { ...answers.part_confirmed, part: { ...answers.part_confirmed.part!, id: "newer" } };
  const page = await openAt("part_confirmed", {
    crop: (_, captureId) => (captureId === answers.part_confirmed.part!.id ? late.promise : Promise.resolve(new Blob([]))),
    takeSample: async () => newer,
  });
  await page.samplePart("Scan the part again");
  const pictures = () => proofs(page, PART).map((card) => pictureIn(card).src);
  const ofTheNewerPhoto = pictures();
  expect(new Set(ofTheNewerPhoto).size).toBe(4);
  await act(async () => late.resolve(new Blob([])));
  expect(pictures()).toEqual(ofTheNewerPhoto);
});

test("the issuer's section on the page is never the one of an older certificate photo", async () => {
  const late = Promise.withResolvers<Blob>();
  const older = answers.certificate_confirmed;
  const newer = { ...older, latest_certificate_attempt: { ...older.latest_certificate_attempt!, id: "newer" } };
  const page = await openAt("certificate_confirmed", {
    crop: (_, captureId) => (captureId === "newer" ? Promise.resolve(new Blob([])) : late.promise), takeSample: async () => newer,
  });
  await page.press("Scan the certificate again");
  await page.pick("Different serial");
  const section = () => pictureIn(button("Enlarge: Issuer's section")).src;
  const ofTheNewerPhoto = section();
  expect(ofTheNewerPhoto).toMatch(/^blob:/);
  await act(async () => late.resolve(new Blob([])));
  expect(section()).toBe(ofTheNewerPhoto);
});

test("a picture that fails after its photo has left the page is no longer a problem", async () => {
  const late = Promise.withResolvers<Blob>();
  const page = await openAt("certificate_confirmed", {
    crop: (_, captureId) => (captureId === answers.part_waiting.pending!.id ? late.promise : Promise.resolve(new Blob([]))),
  });
  await page.samplePart();
  await page.press("Retake");
  await act(async () => late.reject(new Error("offline")));
  expect(page.status()).toBe("");
});

test.each(["opened", "tag_confirmed"] as const)("without two confirmed papers there is no judge's list: %s", async (step) => {
  await openAt(step);
  expect(screen.queryByRole("region", { name: "Before you decide" })).toBeNull();
});

test("a picture opens large and closes again", async () => {
  const page = await openAt("certificate_confirmed");
  await page.samplePart();
  await page.press("Enlarge: Data plate");
  const dialog = within(screen.getByRole("dialog", { name: "Data plate" }));
  expect(dialog.getByRole<HTMLImageElement>("img", { name: /data plate/i }).src).toMatch(/^blob:/);
  await page.user.click(dialog.getByRole("button", { name: "Close" }));
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(document.activeElement, "closing leads back to the picture").toBe(button("Enlarge: Data plate"));
});

test("a click in Safari, which moves no focus, still leads back to the picture", async () => {
  const page = await openAt("certificate_confirmed");
  await page.samplePart();
  button("Export evidence report").focus();
  button("Enlarge: Data plate").click(); // unlike a real press, this moves no focus either
  await page.user.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Close" }));
  expect(document.activeElement).toBe(button("Enlarge: Data plate"));
});

test.each([[1044, 81, true], [453, 475, false]])("a picture of %i by %i opens as a strip: %s", async (naturalWidth, naturalHeight, isStrip) => {
  const page = await openAt("tag_confirmed");
  await page.pick("Different serial");
  const image = pictureIn(button("Enlarge: Part number"));
  Object.defineProperties(image, { naturalWidth: { value: naturalWidth }, naturalHeight: { value: naturalHeight } });
  await page.press("Enlarge: Part number");
  expect(screen.getByRole("dialog").hasAttribute("data-strip")).toBe(isStrip);
});

test("a picture that did not arrive can be asked for again, and the reading can still be confirmed", async () => {
  let failing = true;
  const page = await openAt("certificate_confirmed", {
    crop: async () => { if (failing) throw new Error("offline"); return new Blob([]); },
  });
  await page.samplePart();
  expect(texts(proofs(page, WAITING))[0]).toMatch(LOST);
  expect(page.status()).toBe("A picture could not be loaded. Press it to try again.");
  failing = false;
  await page.press(/^The part: .*could not be loaded/);
  expect(texts(proofs(page, WAITING))[0]).not.toMatch(LOST);
  expect(texts(proofs(page, WAITING))[1]).toMatch(LOST);
  expect(page.status(), "trying again takes the message away").toBe("");
  await page.press("Confirm");
  expect(texts(proofs(page, PART))[0]).not.toMatch(LOST);
});

test("every label and every description on a full worksheet points to something that is there", async () => {
  const page = await openAt("certificate_confirmed");
  for (const name of ["Scan the part", "Training photo", "Confirm"]) {
    await page.press(name);
    const ids = [...document.querySelectorAll("[id]")].map(({ id }) => id);
    expect(ids.length, "no id is used twice").toBe(new Set(ids).size);
    for (const attribute of ["aria-labelledby", "aria-describedby", "for"]) {
      for (const element of document.querySelectorAll(`[${attribute}]`)) expect(ids).toContain(element.getAttribute(attribute));
    }
  }
});
