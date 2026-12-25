// How the worksheet leads through an inspection, with the real rules behind it. The camera has its own tests.
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import { Refused } from "../src/backends/answer";
import { backend as browser } from "../src/backends/browser";
import { backend as server } from "../src/backends/server";
import type { Backend, Inspection } from "../src/backends/types";
import { Desk } from "../src/desk/Desk";
import { answers, openWorksheet, photo, storage } from "./page";
import { takeProblems } from "./setup";

test("a correction typed for one reading never reaches another reading", async () => {
  const page = await openWorksheet();
  await page.press("Training photo");
  await page.user.type(page.correction("Serial number"), "99999");
  await page.press("Retake");
  await page.press("Training photo");
  await page.press("Confirm");
  expect(page.current().tag?.confirmed?.serial).toBe("00482");
});

test("a newer photo also drops the correction typed for the older one", async () => {
  const page = await openWorksheet();
  await page.press("Training photo");
  await page.user.type(page.correction("Serial number"), "99999");
  await page.choose(photo({ part: "1856M94P01", serial: "00482" }));
  expect(page.correction("Serial number").value).toBe("");
});

test("a correction is used for its own reading, and stays there when the server refuses it", async () => {
  const page = await openWorksheet();
  await page.press("Training photo");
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
  const opened = vi.spyOn(HTMLInputElement.prototype, "click");
  await page.press("Training photo");
  await page.press("Choose a photo");
  expect(opened).not.toHaveBeenCalled();
  await act(async () => reading.resolve(page.current()));
  await page.press("Choose a photo");
  expect(opened).toHaveBeenCalledOnce();
});

test("a pressed button shows that the server is working, but only when it takes a while", async () => {
  const reading = Promise.withResolvers<Inspection>();
  const page = await openWorksheet({ takeSample: () => reading.promise });
  await page.press("Training photo");
  const button = screen.getByRole("button", { name: "Training photo" });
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
  await page.press("Training photo");
  expect(page.value("Confirm tag reading", "Serial number")).toBe("00482");
  expect(page.status()).toBe("");
});

test("focus follows the inspection, so a keyboard is never sent back to the top", async () => {
  const page = await openWorksheet();
  const steps = [["Training photo", "candidate"], ["Retake", "camera-title"], ["Training photo", "candidate"],
    ["Confirm", "camera-title"], ["Training photo", "sample"], ["Matching serial · section present", "candidate"], ["Confirm", "review"]] as const;
  for (const [button, place] of steps) {
    await page.press(button);
    expect(page.focus(), button).toBe(place);
  }
});

test("a certificate photo that cannot be used is explained at once", async () => {
  const page = await openWorksheet();
  await page.press("Training photo");
  await page.press("Confirm");
  const cropped = { visibility: "retake", reason: "Show all four corner markers." } as const;
  await page.choose(photo(cropped));
  expect(page.status()).toBe("That photo cannot be used. Show all four corner markers.");
  await page.choose(photo({ serial: "00482", visibility: "section_present", reason: "Heading read." }));
  expect(page.status(), "a good photo needs no message").toBe("");
  await page.press("Retake");
  await page.choose(photo(cropped));
  await page.press("Close inspection");
  expect(page.status(), "the message belongs to the photo, not to the next step").toBe("");
});

test("the results wait until there is a certificate, or a photo of one that cannot be used", async () => {
  const page = await openWorksheet();
  const results = () => screen.queryByRole("button", { name: "Export evidence report" });
  await page.press("Training photo");
  await page.press("Confirm");
  await page.pick("Matching serial · section present");
  expect([page.focus(), results()], "a reading that waits is no result").toEqual(["candidate", null]);
  await page.press("Retake");
  expect(results()).toBeNull();
  await page.choose(photo({ visibility: "retake", reason: "Show all four corner markers." }));
  expect(results(), "the inspector sees what was wrong").not.toBeNull();
});

test("the certificate can be photographed again, and its old values stay until the new ones are confirmed", async () => {
  const page = await openWorksheet();
  for (const name of ["Training photo", "Confirm", "Training photo", "Matching serial · section present", "Confirm"]) await page.press(name);
  await page.press("Scan the certificate again");
  const other = photo({ part: "1856M94P01", serial: "99999", visibility: "section_present" });
  await page.choose(other);
  expect(page.value("Certificate", "Serial number")).toBe("00482");
  await page.press("Retake");
  expect([page.focus(), page.value("Certificate", "Serial number")], "back to the camera").toEqual(["camera-title", "00482"]);
  await page.choose(other);
  await page.press("Confirm");
  expect([page.focus(), page.value("Certificate", "Serial number")]).toEqual(["review", "99999"]);
  expect(screen.queryByRole("region", { name: /^Scan/ }), "the camera has done its work").toBeNull();
});

test("a saved inspection opens again, and part photos stay closed where they cannot be checked", async () => {
  const page = await openWorksheet({
    load: async () => answers.certificate_confirmed, memory: () => storage(["parts-desk-2-case", "0123456789ab"]),
  });
  expect(page.value("Certificate", "Serial number")).toBe("00428");
  expect(screen.getByText("Only the papers are checked here.")).toBeDefined();
  expect(screen.queryByRole("button", { name: "Scan the part" })).toBeNull();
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

test("an inspection is saved with its first photo, so that it is still there after a reload", async () => {
  const memory = storage();
  const page = await openWorksheet({ memory: () => memory });
  await page.press("Training photo");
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
  expect(screen.queryByText(/cannot be shown/)).toBeNull();
  await page.press("Training photo");
  expect(page.value("Confirm tag reading", "Serial number")).toBe("00482");
});

test("coming back to the page never replaces the inspection with an answer that is none", async () => {
  const load = vi.fn<Backend["load"]>(async () => ({ detail: "Welcome." }) as unknown as Inspection).mockResolvedValueOnce(answers.tag_confirmed);
  const page = await openWorksheet({ load, memory: () => storage(["parts-desk-2-case", "0123456789ab"]) });
  await act(async () => { fireEvent(document, new Event("visibilitychange")); });
  expect(page.value("Part tag", "Serial number")).toBe("00482");
});

test("an uploaded photo waits for confirmation like a training photo", async () => {
  const page = await openWorksheet();
  await page.choose(photo({ part: "OTHER123", serial: "77" }));
  expect(page.value("Confirm tag reading", "Part number")).toBe("OTHER123");
  expect(page.current().stage).toBe("confirming_tag");
});

test("after a refusal the worksheet shows what the server has now, and the refusal stays readable", async () => {
  const page = await openWorksheet({
    open: async () => answers.opened, load: async () => answers.tag_confirmed,
    takeSample: async () => { throw new Refused("A tag capture is not expected.", 409); },
  });
  await page.press("Training photo");
  expect(page.value("Part tag", "Serial number")).toBe("00482");
  expect(page.status()).toBe("A tag capture is not expected.");
});

test("a refused sign-in leads to the token, without one more request", async () => {
  const load = vi.fn<() => Promise<Inspection>>(async () => answers.tag_confirmed);
  const page = await openWorksheet({
    open: async () => answers.opened, load, takeSample: async () => { throw new Refused("Sign in first.", 401); },
  });
  await page.press("Training photo");
  expect(page.status()).toBe("Sign in first.");
  expect(load).not.toHaveBeenCalled();
  expect(page.focus()).toBe("token");
  expect(screen.getByLabelText("Operator token").closest("details")!.open).toBe(true);
  const reason = screen.getByRole("status"); // it stays on the screen when the page goes to the token
  expect([reason.textContent, reason.className]).toEqual(["Sign in first.", "status"]);
});

test("coming back to the page shows what another tab did, and never an older state", async () => {
  let latest: Inspection = answers.opened;
  const page = await openWorksheet({ load: async () => latest, memory: () => storage(["parts-desk-2-case", "0123456789ab"]) });
  const comeBack = () => act(async () => { fireEvent(document, new Event("visibilitychange")); });
  latest = answers.tag_confirmed;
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
  const page = await openWorksheet({ load: async () => answers.part_confirmed, memory: () => storage(["parts-desk-2-case", "0123456789ab"]) });
  const saved: string[] = [];
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function click(this: HTMLAnchorElement) {
    saved.push(this.download, this.href);
  });
  await page.press("Export evidence report");
  expect(saved).toEqual([`parts-desk-${answers.part_confirmed.id}.json`, expect.stringMatching(/^blob:/)]);
});

test("a closed inspection takes no more photos", async () => {
  const page = await openWorksheet();
  for (const name of ["Training photo", "Confirm", "Training photo", "Matching serial · section present", "Confirm"]) await page.press(name);
  expect(screen.getByRole("button", { name: "Scan the certificate again" })).toBeDefined();
  await page.press("Close inspection");
  expect(page.value("Certificate", "Serial number"), "the results stay").toBe("00482");
  expect(screen.queryAllByRole("button", { name: /^Scan|^Training|^Choose/ })).toEqual([]);
  expect(screen.getByRole<HTMLButtonElement>("button", { name: "Close inspection" }).disabled).toBe(true);
});

test("the page asks for made-up papers, and says when a photo leaves the device", () => {
  for (const backend of [server, browser]) {
    render(<Desk backend={backend} />);
    expect(screen.getByText(/Never scan a real certificate\./).textContent).toMatch(/A photo goes to the server when you press the button/);
    cleanup();
  }
});
