// How the worksheet reaches its cases in the app: the API of the Parts Desk server.
import { answerOf, ask, fileOf } from "./answer";
import type { Backend, Inspection } from "./types";

const NO_PART_MODEL = "This server has no part model, so it takes no photos of the part. The README explains how to add one.";

let token = "";
const auth = (): Record<string, string> => (token ? { Authorization: `Bearer ${token}` } : {});
const caseUrl = (id: string, tail = "") => `/api/inspections/${encodeURIComponent(id)}${tail}`;

async function call<Answer = Inspection>(path: string, request: RequestInit = {}): Promise<Answer> {
  const response = await ask(path, { cache: "no-store", ...request, headers: { ...auth(), ...request.headers } });
  return answerOf(response, "That request was not accepted.");
}

const post = (path: string, body: object = {}) =>
  call(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

const download = async (path: string, refusal: string) =>
  fileOf(await ask(path, { headers: auth(), cache: "no-store" }), refusal);

export const backend: Backend = {
  needsToken: true,
  notice: "",
  memory: () => sessionStorage,
  signIn: (value) => { token = value; },
  whyNoPartPhotos: async () => ((await call<{ part_photos?: boolean }>("/api/config")).part_photos ? "" : NO_PART_MODEL),
  open: () => post("/api/inspections"),
  load: (id) => call(caseUrl(id)),
  takeSample: (id, name) => post(caseUrl(id, "/fixtures"), { variant: name }),
  upload: (id, kind, photo) => {
    const body = new FormData();
    body.append("photo", photo);
    return call(caseUrl(id, `/uploads/${kind}`), { method: "POST", body });
  },
  confirm: (id, captureId, corrections) => post(caseUrl(id, `/captures/${captureId}/confirm`), corrections),
  retake: (id, captureId) => post(caseUrl(id, `/captures/${captureId}/retake`)),
  close: (id) => post(caseUrl(id, "/close")),
  crop: (id, captureId, subject) => download(
    caseUrl(id, `/captures/${captureId}/${subject ? `findings/${subject}` : "crop"}`), "The evidence picture could not be loaded."),
  report: (id) => download(caseUrl(id, "/report"), "The report could not be exported."),
};
