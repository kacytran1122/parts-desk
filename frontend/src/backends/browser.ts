// How the worksheet reaches its cases on the public site: they stay in this browser.
// Only the photo being read goes to the server, which answers and keeps nothing.
import { answerOf, ask, fileOf, Refused } from "./answer";
import * as cases from "./cases";
import type { Backend, Inspection, Kind } from "./types";

const PHOTO_LIMIT_BYTES = 12 * 1024 * 1024;
const NOT_READABLE = 422;
const STORAGE_OFF = "This browser is not saving cases. Allow site storage, then start a new inspection.";
const ONLY_PAPERS = "This demo has no part model, so it checks only the papers.";
const JPEG_START = 0xff; // the first byte of every JPEG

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

function pictureOf(base64: string): Blob {
  const bytes = bytesOf(base64);
  return new Blob([bytes], { type: bytes[0] === JPEG_START ? "image/jpeg" : "image/png" });
}

async function sha256(bytes: Uint8Array<ArrayBuffer>): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  return [...new Uint8Array(digest)].map((byte) => byte.toString(16).padStart(2, "0")).join("");
}

async function analyze(kind: Kind, photo: Blob): Promise<cases.Reading> {
  if (photo.size > PHOTO_LIMIT_BYTES) throw new Error("Use a photo under 12 MB.");
  const response = await ask(`/api/analyze/${kind}`, {
    method: "POST", headers: { "Content-Type": "application/octet-stream" }, body: photo,
  });
  const reading = cases.readingFrom(await answerOf(response, "The photo could not be read. Try again."));
  return { ...reading, crop_sha256: reading.crop_sha256 ?? (reading.crop && await sha256(bytesOf(reading.crop))) };
}

async function capture(id: string, kind: Kind, source: cases.Source, photo: Blob): Promise<Inspection> {
  cases.requireCapture(await read(id), kind);
  try {
    const reading = await analyze(kind, photo);
    return await update(id, (item) => cases.record(item, { ...reading, kind, source }));
  } catch (error) {
    if (error instanceof Refused && error.status === NOT_READABLE) {
      await update(id, (item) => cases.recordUnreadable(item, kind, source, error.message));
    }
    throw error;
  }
}

/** The training photos of the part and its tag are named after them. All others show certificates. */
const kindOf = (sample: string): Kind => (sample === "part" || sample === "tag" ? sample : "certificate");
const sample = async (name: string) =>
  fileOf(await ask(`/static/fixtures/${name}.${name === "part" ? "jpg" : "png"}`), "The training photo could not be loaded.");

export const backend: Backend = {
  needsToken: false,
  stageScan: (id, captureId) => update(id, (item) => cases.stageScan(item, captureId)),
  confirmReview: (id, captureId, tag, paper) => update(id, (item) => cases.confirmReview(item, captureId, tag, paper)),
  notice: "Cases stay in this browser. The server discards photos after analysis.",
  memory: () => localStorage,
  signIn: () => {},
  whyNoPartPhotos: async () => {
    const { part_photos: canCheckParts } = await answerOf<{ part_photos?: boolean }>(await ask("/api/config"), "The demo does not answer. Try again.");
    return canCheckParts ? "" : ONLY_PAPERS;
  },
  open: () => insert(cases.openCase()),
  load: async (id) => cases.view(await read(id)),
  takeSample: async (id, name) => capture(id, kindOf(name), "training_fixture", await sample(name)),
  upload: (id, kind, photo) => capture(id, kind, "inspector_upload", photo),
  confirm: (id, captureId, corrections) => update(id, (item) => cases.confirm(item, captureId, corrections)),
  retake: (id, captureId) => update(id, (item) => cases.retake(item, captureId)),
  close: (id) => update(id, cases.close),
  crop: async (id, captureId, subject) => {
    const photo = (await read(id)).captures.find((entry) => entry.id === captureId);
    const { crop } = (subject ? photo?.findings?.find((finding) => finding.subject === subject) : photo) ?? {};
    if (!crop) throw new Error("The evidence picture is no longer kept.");
    return pictureOf(crop);
  },
  report: async (id) => {
    const item = cases.view(await read(id));
    const exported_at = Date.now() / 1000;
    const object = item.staged?.find((entry) => entry.kind === "part");
    const body = object && item.stage === "awaiting_tag" && !item.pending
      ? { id, exported_at, mode: "visual_only", identity_verified: false, certificate_checked: false,
          original_sha256: object.original_sha256, outline: object.agent_findings?.find((entry) => entry.subject === "part"),
          visual_evidence: object.agent_findings,
          human_determination: "Visual reference only. This report approves nothing." }
      : { ...item, exported_at };
    return new Blob([`${JSON.stringify(body, null, 2)}\n`], { type: "application/json" });
  },
};
