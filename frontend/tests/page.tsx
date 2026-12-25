// Opens the worksheet in a simulated browser, with the real inspection rules (cases.ts) behind it instead of a server.
// A test can put `answers` in their place: what the real server said in one whole inspection.
// tests/test_worksheet.py records them, and fails when the server answers something else.
import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import * as cases from "../src/backends/cases";
import type { Backend, Inspection, Kind } from "../src/backends/types";
import { Desk } from "../src/desk/Desk";
import recorded from "./answers.json";

export const answers = recorded as Record<keyof typeof recorded, Inspection>;

type Photo = Partial<cases.Reading>;
const SAMPLES: Record<string, Photo> = {
  part: { part: "1856M94P01", serial: "00482", reason: "The part looks like a cylinder." },
  tag: { part: "1856M94P01", serial: "00482", reason: "Training QR decoded." },
  clean: { part: "1856M94P01", serial: "00482", visibility: "section_present", reason: "Heading read." },
};
const NOTHING_READ: cases.Reading = {
  part: null, serial: null, description: null, visibility: null, reason: "Read.", observations: [],
  original_sha256: "a", crop_sha256: null, crop: null,
};

/** The samples of the part and the tag are named after them. All others show certificates. */
const kindOf = (sample: string): Kind => (sample === "part" || sample === "tag" ? sample : "certificate");

/** A file to upload, and what is read from it. */
export const photo = (reading: Photo = {}) =>
  Object.assign(new File(["a photo"], "photo.png", { type: "image/png" }), { reading });

/** A place to keep things that only this test sees. */
export function storage(...entries: [string, string][]) {
  const kept = new Map(entries);
  return {
    kept,
    getItem: (key: string) => kept.get(key) ?? null,
    setItem: (key: string, value: string) => void kept.set(key, value),
    removeItem: (key: string) => void kept.delete(key),
  };
}

/** The rules of the public site, without its database and its server. */
function rules() {
  let item = cases.openCase();
  const memory = storage();
  const now = (next = item) => {
    item = next;
    return cases.view(item);
  };
  const record = (kind: Kind, source: cases.Source, reading: Photo = {}) =>
    now(cases.record(item, { ...NOTHING_READ, ...reading, kind, source }));
  const backend: Backend = {
    needsToken: true, notice: "", memory: () => memory, signIn() {}, whyNoPartPhotos: async () => "Only the papers are checked here.",
    open: async () => now(cases.openCase()), load: async () => now(),
    takeSample: async (_, name) => record(kindOf(name), "training_fixture", SAMPLES[name]),
    upload: async (_, kind, file) => record(kind, "inspector_upload", (file as ReturnType<typeof photo>).reading),
    confirm: async (_, id, values) => now(cases.confirm(item, id, values)),
    retake: async (_, id) => now(cases.retake(item, id)), close: async () => now(cases.close(item)),
    crop: async () => new Blob([]), report: async () => new Blob([]),
  };
  return { backend, now };
}

/** Load the worksheet. `changes` replaces parts of the backend for one test. Without a camera, it takes files. */
export async function openWorksheet(changes: Partial<Backend> = {}) {
  const { backend, now } = rules();
  const user = userEvent.setup();
  render(<Desk backend={{ ...backend, ...changes }} />);
  await act(async () => {}); // by now it has looked for a saved inspection
  const card = (name: string | RegExp) => screen.getByRole("region", { name });
  const press = (name: string | RegExp) => user.click(screen.getByRole("button", { name }));
  return {
    user, card, press, current: () => now(),
    /** Take one of the training certificates from their list. */
    pick: async (title: string) => {
      await press("Training photo");
      await press(title);
    },
    choose: (file = photo()) => user.upload(document.querySelector<HTMLInputElement>("input[type=file]")!, file),
    correction: (name: string) => within(card(/^Confirm/)).getByLabelText<HTMLInputElement>(name),
    status: () => screen.getByRole("status").textContent,
    focus: () => document.activeElement?.id,
    /** The value beside a name on one card. */
    value: (name: string | RegExp, field: string) => within(card(name)).getByText(field, { selector: "dt" }).nextElementSibling?.textContent,
  };
}
