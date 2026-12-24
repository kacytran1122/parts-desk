// How the worksheet leads through an inspection, with the real rules behind it.
import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import { Refused } from "../src/backends/answer";
import type { Inspection } from "../src/backends/types";
import { answers, openWorksheet, photo, storage } from "./page";
import { takeProblems } from "./setup";

test("a correction typed for one reading never reaches another reading", async () => {
  const page = await openWorksheet();
  await page.press("New inspection");
  await page.press("Read training QR");
  await page.user.type(page.correction("Serial number"), "99999");
  await page.press("Retake");
  await page.press("Read training QR");
  await page.press("Confirm");
  expect(page.current().tag?.confirmed?.serial).toBe("00482");
});

test("a newer photo also drops the correction typed for the older one", async () => {
  const page = await openWorksheet();
  await page.press("New inspection");
  await page.press("Read training QR");
  await page.user.type(page.correction("Serial number"), "99999");
  await page.press("Read training QR");
  expect(page.correction("Serial number").value).toBe("");
});

test("a correction is used for its own reading, and stays there when the server refuses it", async () => {
  const page = await openWorksheet();
  await page.press("New inspection");
  await page.press("Read training QR");
  await page.user.type(page.correction("Serial number"), "not valid");
  await page.press("Confirm");
  expect(page.status()).toMatch(/only letters, digits/);
  expect(page.correction("Serial number").value).toBe("not valid");
  await page.user.clear(page.correction("Serial number"));
  await page.user.type(page.correction("Serial number"), "00777");
  await page.press("Confirm");
  expect(page.current().tag?.confirmed?.serial).toBe("00777");
  expect(page.status()).toBe("");
});

test("the photo picker stays closed while another photo is being read", async () => {
  const reading = Promise.withResolvers<Inspection>();
  const page = await openWorksheet({ takeSample: () => reading.promise });
  await page.press("New inspection");
  const opened = vi.spyOn(HTMLInputElement.prototype, "click");
  await page.press("Read training QR");
  await page.press("Upload tag photo");
  expect(opened).not.toHaveBeenCalled();
  await act(async () => reading.resolve(page.current()));
  await page.press("Upload tag photo");
  expect(opened).toHaveBeenCalledOnce();
});

test("a pressed button shows that the server is working, but only when it takes a while", async () => {
  const reading = Promise.withResolvers<Inspection>();
  const page = await openWorksheet({ takeSample: () => reading.promise });
  await page.press("New inspection");
  await page.press("Read training QR");
  const button = screen.getByRole("button", { name: "Read training QR" });
  expect([page.status(), button.dataset.working]).toEqual(["", undefined]);
  await waitFor(() => expect(page.status()).toBe("Working on it…"));
  expect(button.dataset.working).toBeDefined();
  expect(document.querySelectorAll("[aria-busy=true]")).toHaveLength(1);
  await act(async () => reading.resolve(page.current()));
  expect([page.status(), button.dataset.working]).toEqual(["", undefined]);
  expect(document.querySelectorAll("[aria-busy=true]")).toHaveLength(0);
});

test("the worksheet works when the browser blocks storage", async () => {
  const page = await openWorksheet({ memory: () => { throw new Error("SecurityError"); } });
  await page.press("New inspection");
  await page.press("Read training QR");
  expect(page.value("Confirm tag reading", "Serial number")).toBe("00482");
  expect(page.status()).toBe("");
});

test("focus follows the inspection, so a keyboard is never sent back to the top", async () => {
  const page = await openWorksheet();
  const steps = [["New inspection", "tag-title"], ["Read training QR", "candidate"], ["Retake", "tag-title"],
    ["Read training QR", "candidate"], ["Confirm", "cert-title"], ["Analyze photo", "candidate"], ["Confirm", "review"]] as const;
  for (const [button, place] of steps) {
    if (button === "Analyze photo") await page.user.selectOptions(screen.getByLabelText("Training photo"), "clean");
    await page.press(button);
    expect(page.focus(), button).toBe(place);
  }
});

test("a certificate photo that cannot be used is explained at once", async () => {
  const page = await openWorksheet();
  await page.press("New inspection");
  await page.press("Read training QR");
  await page.press("Confirm");
  const cropped = { visibility: "retake", reason: "Show all four corner markers." } as const;
  await page.choose("Certificate photo", photo(cropped));
  expect(page.status()).toBe("That photo cannot be used. Show all four corner markers.");
  await page.choose("Certificate photo", photo({ serial: "00482", visibility: "section_present", reason: "Heading read." }));
  expect(page.status(), "a good photo needs no message").toBe("");
  await page.press("Retake");
  await page.choose("Certificate photo", photo(cropped));
  await page.press("Close inspection");
  expect(page.status(), "the message belongs to the photo, not to the next step").toBe("");
});

test("a saved inspection opens again, and part photos stay closed where they cannot be checked", async () => {
  const page = await openWorksheet({
    load: async () => answers.certificate_confirmed, memory: () => storage(["parts-desk-2-case", "0123456789ab"]),
  });
  expect(page.value("Certificate photo", "Serial number")).toBe("00428");
  expect(page.card("Photo of the part").textContent).toContain("Only the papers are checked here.");
  expect(screen.queryByRole("button", { name: "Upload part photo" })).toBeNull();
  expect(document.activeElement, "opening the page does not move the focus").toBe(document.body);
});

test("a saved case that is gone is forgotten and explained", async () => {
  const memory = storage(["parts-desk-2-case", "0123456789ab"]);
  const page = await openWorksheet({
    load: async () => { throw new Refused("Inspection was not found.", 404); }, memory: () => memory,
  });
  expect(page.status()).toMatch(/no longer here/);
  expect(memory.kept.size).toBe(0);
});

test("a new inspection is saved, so that it is still there after the page was closed", async () => {
  const memory = storage();
  const page = await openWorksheet({ memory: () => memory });
  await page.press("New inspection");
  expect([...memory.kept]).toEqual([["parts-desk-2-case", page.current().id]]);
});

test("an answer that is no inspection leaves the page standing, and a new inspection still works", async () => {
  const page = await openWorksheet({
    load: async () => ({ id: "0123456789ab", detail: "Welcome to the airport Wi-Fi." }) as unknown as Inspection,
    memory: () => storage(["parts-desk-2-case", "0123456789ab"]),
  });
  expect(screen.getByRole("alert").textContent).toBe("This inspection cannot be shown. Reload the page, or start a new inspection.");
  expect(takeProblems(), "the reason is on the console").not.toEqual([]);
  await page.press("New inspection");
  expect(screen.queryByRole("alert")).toBeNull();
  expect(page.value("Part tag", "Serial number")).toBe("Not captured");
});

test("coming back to the page never replaces the inspection with an answer that is none", async () => {
  const page = await openWorksheet({ open: async () => answers.tag_confirmed, load: async () => ({ detail: "Welcome." }) as unknown as Inspection });
  await page.press("New inspection");
  await act(async () => { fireEvent(document, new Event("visibilitychange")); });
  expect(page.value("Part tag", "Serial number")).toBe("00482");
});

test("an uploaded photo waits for confirmation like a training photo", async () => {
  const page = await openWorksheet();
  await page.press("New inspection");
  await page.choose("Part tag", photo({ part: "OTHER123", serial: "77" }));
  expect(page.value("Confirm tag reading", "Part number")).toBe("OTHER123");
  expect(page.current().stage).toBe("confirming_tag");
});

test("after a refusal the worksheet shows what the server has now, and the refusal stays readable", async () => {
  const page = await openWorksheet({
    open: async () => answers.opened, load: async () => answers.tag_confirmed,
    takeSample: async () => { throw new Refused("A tag capture is not expected.", 409); },
  });
  await page.press("New inspection");
  await page.press("Read training QR");
  expect(page.value("Part tag", "Serial number")).toBe("00482");
  expect(page.status()).toBe("A tag capture is not expected.");
});

test("a refused sign-in is not answered with one more request", async () => {
  const load = vi.fn<() => Promise<Inspection>>(async () => answers.tag_confirmed);
  const page = await openWorksheet({
    open: async () => answers.opened, load, takeSample: async () => { throw new Refused("Sign in first.", 401); },
  });
  await page.press("New inspection");
  await page.press("Read training QR");
  expect(page.status()).toBe("Sign in first.");
  expect(load).not.toHaveBeenCalled();
});

test("coming back to the page shows what another tab did, and never an older state", async () => {
  let latest: Inspection = answers.tag_confirmed;
  const page = await openWorksheet({ open: async () => answers.opened, load: async () => latest });
  await page.press("New inspection");
  const comeBack = () => act(async () => { fireEvent(document, new Event("visibilitychange")); });
  await comeBack();
  expect(page.value("Part tag", "Serial number")).toBe("00482");
  latest = answers.opened;
  await comeBack();
  expect(page.value("Part tag", "Serial number")).toBe("00482");
});

test("the operator's token signs in, and then the saved inspection opens", async () => {
  let token = "";
  const page = await openWorksheet({
    signIn: (value) => { token = value; }, memory: () => storage(["parts-desk-2-case", "0123456789ab"]),
    load: async () => {
      if (token !== "secret") throw new Refused("Operator access is required.", 401);
      return answers.tag_confirmed;
    },
  });
  expect(page.status()).toBe("Operator access is required.");
  await page.user.type(screen.getByLabelText("Operator token"), " secret ");
  await page.user.tab();
  expect(page.value("Part tag", "Serial number")).toBe("00482");
  expect(page.status()).toBe("");
});

test("a site without a sign-in says where the cases are, and asks for no token", async () => {
  await openWorksheet({ needsToken: false, notice: "Cases stay in this browser." });
  expect(screen.getByText("Cases stay in this browser.")).toBeDefined();
  expect(screen.queryByLabelText("Operator token")).toBeNull();
});

test("the report is saved under the number of its case", async () => {
  const page = await openWorksheet({ open: async () => answers.part_confirmed });
  await page.press("New inspection");
  const saved: string[] = [];
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function click(this: HTMLAnchorElement) {
    saved.push(this.download, this.href);
  });
  await page.press("Export evidence report");
  expect(saved).toEqual([`parts-desk-${answers.part_confirmed.id}.json`, expect.stringMatching(/^blob:/)]);
});

test("a closed inspection takes no more photos", async () => {
  const page = await openWorksheet();
  await page.press("New inspection");
  await page.press("Close inspection");
  expect(page.value("Certificate photo", "Serial number")).toBe("Not captured");
  for (const name of ["Analyze photo", "Upload certificate", "Close inspection"]) {
    expect(screen.getByRole<HTMLButtonElement>("button", { name }).disabled, name).toBe(true);
  }
  expect(screen.queryByRole("button", { name: "Read training QR" })).toBeNull();
});

test("the worksheet asks for made-up papers beside the upload button", async () => {
  const page = await openWorksheet();
  await page.press("New inspection");
  expect(page.card("Certificate photo").textContent).toMatch(/Never upload a real certificate\. Photos are sent to the server/);
});
