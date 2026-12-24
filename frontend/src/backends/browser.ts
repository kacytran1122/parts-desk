// How the worksheet reaches its cases on the public site: they stay in this browser.
// Only the photo being read goes to the server, which answers and keeps nothing.
import { answerOf, ask, fileOf, Refused } from "./answer";
import * as cases from "./cases";
import type { Backend, Inspection } from "./types";

const PHOTO_LIMIT_BYTES = 12 * 1024 * 1024;
const NOT_READABLE = 422;
const STORAGE_OFF = "This browser is not saving cases. Allow site storage, then start a new inspection.";
const ONLY_PAPERS = "This public demo checks only the papers. Parts Desk on your own server can also check a photo of the part.";

/** Open the storage once, and again if the browser closed it or the first try failed. */
let opened: Promise<IDBDatabase> | null = null;
function database(): Promise<IDBDatabase> {
  opened ??= new Promise<IDBDatabase>((resolve, reject) => {
    const request = indexedDB.open("parts-desk-2", 1);
    request.onupgradeneeded = () => request.result.createObjectStore("cases", { keyPath: "id" });
    request.onsuccess = () => {
      request.result.onclose = () => { opened = null; };
      resolve(request.result);
    };
    request.onerror = () => reject(new Error(STORAGE_OFF));
  }).catch(() => {
    opened = null;
    throw new Error(STORAGE_OFF);
  });
  return opened;
}

/** Read one case, change it and save it as a single step, so two tabs cannot mix their changes. */
async function change(id: string, edit: (item: cases.StoredCase) => cases.StoredCase): Promise<cases.StoredCase> {
  const db = await database();
  return new Promise((resolve, reject) => {
    const saving = db.transaction("cases", "readwrite");
    const store = saving.objectStore("cases");
    const reading: IDBRequest<cases.StoredCase | undefined> = store.get(id);
    let result: cases.StoredCase;
    let problem: unknown;
    reading.onsuccess = () => {
      try {
        if (!reading.result) throw new Refused("This inspection is not in this browser.", 404);
        result = edit(reading.result);
        if (result !== reading.result) store.put(result);
      } catch (error) {
        problem = error;
        saving.abort();
      }
    };
    saving.oncomplete = () => resolve(result);
    saving.onabort = () => reject(problem ?? new Error(STORAGE_OFF));
  });
}

async function insert(item: cases.StoredCase): Promise<Inspection> {
  const db = await database();
  return new Promise((resolve, reject) => {
    const saving = db.transaction("cases", "readwrite");
    saving.objectStore("cases").put(item);
    saving.oncomplete = () => resolve(cases.view(item));
    saving.onabort = () => reject(new Error(STORAGE_OFF));
  });
}

const read = (id: string) => change(id, (item) => item);
const update = async (id: string, edit: (item: cases.StoredCase) => cases.StoredCase) => cases.view(await change(id, edit));
const bytesOf = (base64: string) => Uint8Array.from(atob(base64), (letter) => letter.charCodeAt(0));

async function sha256(bytes: Uint8Array<ArrayBuffer>): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  return [...new Uint8Array(digest)].map((byte) => byte.toString(16).padStart(2, "0")).join("");
}

async function analyze(kind: cases.PaperKind, photo: Blob): Promise<cases.Reading> {
  if (photo.size > PHOTO_LIMIT_BYTES) throw new Error("Use a photo under 12 MB.");
  const response = await ask(`/api/analyze/${kind}`, {
    method: "POST", headers: { "Content-Type": "application/octet-stream" }, body: photo,
  });
  const reading = cases.readingFrom(await answerOf(response, "The photo could not be read. Try again."));
  return { ...reading, crop_sha256: reading.crop && await sha256(bytesOf(reading.crop)) };
}

async function capture(id: string, kind: cases.PaperKind, source: cases.Source, photo: Blob): Promise<Inspection> {
  cases.requireCapture(await read(id), kind);
  try {
    const reading = await analyze(kind, photo);
    return await update(id, (item) => cases.record(item, { ...reading, kind, source }));
  } catch (error) {
    if (error instanceof Refused && error.status === NOT_READABLE) {
      await update(id, (item) => cases.recordUnreadable(item, source, error.message));
    }
    throw error;
  }
}

const sample = async (name: string) =>
  fileOf(await ask(`/static/fixtures/${name}.png`), "The training photo could not be loaded.");

export const backend: Backend = {
  needsToken: false,
  notice: "Cases stay in this browser. Photos go to the server only to be read, and are not kept.",
  memory: () => localStorage,
  signIn: () => {},
  whyNoPartPhotos: async () => ONLY_PAPERS,
  open: () => insert(cases.openCase()),
  load: async (id) => cases.view(await read(id)),
  takeSample: async (id, name) => capture(id, name === "tag" ? "tag" : "certificate", "training_fixture", await sample(name)),
  upload: async (id, kind, photo) => {
    if (kind === "part") throw new Error(ONLY_PAPERS);
    return capture(id, kind, "inspector_upload", photo);
  },
  confirm: (id, captureId, corrections) => update(id, (item) => cases.confirm(item, captureId, corrections)),
  retake: (id, captureId) => update(id, (item) => cases.retake(item, captureId)),
  close: (id) => update(id, cases.close),
  crop: async (id, captureId) => {
    const { crop } = (await read(id)).captures.find((entry) => entry.id === captureId) ?? {};
    if (!crop) throw new Error("The evidence picture is no longer kept.");
    return new Blob([bytesOf(crop)], { type: "image/png" });
  },
  report: async (id) => {
    const body = { ...cases.view(await read(id)), exported_at: Date.now() / 1000 };
    return new Blob([`${JSON.stringify(body, null, 2)}\n`], { type: "application/json" });
  },
};
