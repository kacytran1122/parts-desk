// What the worksheet knows and does. The components only show it.
// One action runs at a time, and afterwards the page shows the case as the server has it.
import { Refused } from "../backends/answer";
import type { Backend, Capture, Corrections, Inspection, Kind, Plan, Stage, Task } from "../backends/types";
import { type Sample, TRAINING_PHOTOS } from "./scenes";

const SAVED_CASE = "parts-desk-2-case";
const WORKING = "Working on it…";
const LOST_PICTURE = "A picture could not be loaded. Press it to try again.";
const SPINNER_DELAY_MS = 180;
const DOWNLOAD_TIME_MS = 1000;
const SIGN_IN_NEEDED = 401;
const SIGN_IN_ERRORS = new Set([SIGN_IN_NEEDED, 429]);
const NOT_FOUND = 404;
const NOT_USABLE = 422;
/** The stages in which the inspector can choose what to photograph. In the others, the step itself says it. */
const STAGES_WITH_A_CHOICE: ReadonlySet<Stage> = new Set(["awaiting_tag", "review_ready"]);

/** The inspector's own photo. While it is being read, it has no reading yet. */
interface Photo {
  address: string;
  captureId: string | null;
}

export interface SheetState {
  /** False until the page has looked for a saved inspection. The camera waits for that. */
  isReady: boolean;
  inspection: Inspection | null;
  /** The inspection to go back to: a finished one that made room for the camera, or the one left for a visit. */
  earlier: Inspection | null;
  /** Whether the inspector only visits this inspection. The one that they work on is then `earlier`. */
  isVisit: boolean;
  /** What the inspector chose to photograph: only the tag at the start, or something once more after both papers. */
  extra: Kind | null;
  photo: Photo | null;
  /** What the status line says. */
  message: string;
  /** Whether that is about a photo that was just taken or picked. The camera then shows it beside its picture. */
  isAboutPhoto: boolean;
  /** The id of the button that is taking a while. Empty when the page itself started the work. */
  working: string | null;
  /** Why parts cannot be checked here. Empty when they can, null until the server was asked. */
  noPartPhotos: string | null;
  /** Where the inspector continues, by element id. A new object after every step that leads somewhere. */
  next: { place: string } | null;
}

/** What the planner puts next. Nothing once the inspection is closed, or where nobody plans. */
export const nextTask = (plan: Plan | null | undefined): Task | undefined => plan?.tasks.find(({ status }) => status === "next");

type Aim = Pick<SheetState, "inspection" | "extra"> & Partial<Pick<SheetState, "noPartPhotos">>;

/** What the camera looks for now. Nothing, while a reading waits for the inspector. */
export function subjectOf({ inspection, extra, noPartPhotos }: Aim): Kind | null {
  const stage = inspection ? inspection.stage : "awaiting_tag";
  if (stage === "awaiting_certificate") return "certificate";
  if (stage === "review_ready") return extra;
  if (stage !== "awaiting_tag") return null;
  if (inspection?.staged?.length) return extra === "tag" ? "tag" : null;
  if (noPartPhotos) return "tag";
  // The object comes first. Its tag is needed alone only when the photo of the part did not show its numbers.
  return extra ?? nextTask(inspection?.plan)?.photo ?? (inspection?.part ? "tag" : "part");
}

/** What another tab or the server has now. A choice for the camera ends with the step that it was made in. */
const asItIsNow = (latest: Inspection, { extra, inspection }: SheetState): Partial<SheetState> =>
  ({ inspection: latest, extra: latest.stage === inspection?.stage ? extra : null });

/** A message about a photo that failed, and how to take a better one if several of the same thing have failed. */
function withAdvice(message: string, kind: Kind | null, { plan }: Inspection): string {
  return plan?.advice && nextTask(plan)?.photo === kind ? `${message} ${plan.advice}` : message;
}

const isFinished = ({ stage }: Inspection) => stage === "review_ready" || stage === "closed";

/** Whether the visitor followed a link or typed the address. After a reload, the page stays as it was. */
function cameByLink(): boolean {
  const [visit] = performance.getEntriesByType("navigation") as PerformanceNavigationTiming[];
  return visit?.type === "navigate";
}

function nextPlace(now: Inspection, before: Inspection | null, extra: Kind | null): string | undefined {
  if (now.pending && now.pending.id !== before?.pending?.id) return "candidate";
  if (now.stage === "awaiting_tag" && now.staged?.length && !before?.staged?.length) return "review";
  if (now.stage === before?.stage) return undefined;
  if (subjectOf({ inspection: now, extra })) return "camera-title";
  return before?.stage === "confirming_part" && now.stage === "review_ready" ? "judge-title" : "review";
}

/** What follows from the inspector's own action: where to continue, and why a photo cannot be used. */
function afterwards(now: Inspection, before: Inspection | null, extra: Kind | null): Partial<SheetState> {
  const place = nextPlace(now, before, extra);
  // A certificate photo that cannot be used changes little on the page, so say what is wrong with it.
  const attempt = now.latest_certificate_attempt;
  const rejected = attempt?.visibility === "retake" && attempt.id !== before?.latest_certificate_attempt?.id;
  const message = rejected ? withAdvice(`That photo cannot be used. ${attempt.reason}`, "certificate", now) : "";
  return { message, ...(place && { next: { place } }) };
}

/** A photo that was just read goes beside its reading. One that led to no reading goes away. */
function photoAfter(photo: Photo | null, now: Inspection | null, before: Inspection | null): Photo | null {
  if (!photo || photo.captureId) return photo;
  const reading = now?.pending?.id;
  return reading && reading !== before?.pending?.id ? { ...photo, captureId: reading } : null;
}

function saveAs(name: string, data: Blob) {
  const address = URL.createObjectURL(data);
  Object.assign(document.createElement("a"), { href: address, download: name }).click();
  setTimeout(() => URL.revokeObjectURL(address), DOWNLOAD_TIME_MS);
}

export class Worksheet {
  readonly #backend: Backend;
  readonly #watchers = new Set<() => void>();
  /** "capture subject" -> the address of that picture, once it has arrived. */
  readonly #pictures = new Map<string, Promise<string>>();
  #state: SheetState = {
    isReady: false, inspection: null, earlier: null, isVisit: false, extra: null, photo: null, message: "", isAboutPhoto: false,
    working: null, noPartPhotos: null, next: null,
  };
  #busy = false;

  constructor(backend: Backend) {
    this.#backend = backend;
  }

  readonly state = (): SheetState => this.#state;
  readonly subscribe = (watcher: () => void) => {
    this.#watchers.add(watcher);
    return () => void this.#watchers.delete(watcher);
  };
  get quick(): boolean { return Boolean(this.#backend.confirmReview); }
  confirmReview = (captureId: string, tag: Corrections, paper: Corrections) =>
    this.#onCase("confirm", ({ id }) => this.#backend.confirmReview!(id, captureId, tag, paper), null);

  get isBusy(): boolean {
    return this.#busy;
  }

  takeSample = (button: string, kind: Kind, { name, file }: Sample) => this.#onPhoto(button, () =>
    this.#read(kind, `${TRAINING_PHOTOS}/${file}`, (id) => this.#backend.takeSample(id, name)));

  /** Send a photo: a file, or the one that the camera takes now. */
  upload = (button: string, kind: Kind, source: Blob | (() => Promise<Blob>)) => this.#onPhoto(button, async () => {
    const photo = typeof source === "function" ? await source() : source;
    return this.#read(kind, URL.createObjectURL(photo), (id) => this.#backend.upload(id, kind, photo));
  });

  confirm = (captureId: string, corrections: Corrections) =>
    this.#onCase("confirm", ({ id }) => this.#backend.confirm(id, captureId, corrections), null);
  /** Reject a reading. The camera then waits for a better photo of the same thing. */
  retake = ({ id: captureId, kind }: Capture) => {
    const isFirstScan = kind === "part" && !this.#state.inspection?.certificate; // the plan knows when the tag alone is better
    return this.#onCase("retake", ({ id }) => this.#backend.retake(id, captureId), isFirstScan ? null : kind);
  };
  close = () => this.#onCase("close", ({ id }) => this.#backend.close(id));
  exportReport = () => this.#onCase("export", async ({ id }) => saveAs(`parts-desk-${id}.json`, await this.#backend.report(id)));

  signIn = (token: string) => this.#backend.signIn(token);

  /** Go on with the inspection that was on this page before. A finished one makes room for the camera. */
  restore = () => this.#perform("", async () => {
    await this.#askAboutPartPhotos().catch(() => {}); // the next photo asks again, and then says what is wrong
    const id = this.#withMemory((memory) => memory.getItem(SAVED_CASE));
    if (!id) return undefined;
    const found = await this.#loadSaved(id);
    if (this.#state.inspection || !isFinished(found) || !cameByLink()) return found;
    this.#show({ earlier: found });
    return undefined;
  });

  openEarlier = () => this.#turnTo("review", { inspection: this.#state.earlier, earlier: null, isVisit: false, extra: null });
  /** Look at another inspection. The one that the inspector works on waits, and is one press away. */
  showCase = async (id: string) => {
    let found: Inspection | undefined;
    await this.#perform(`case-${id}`, async () => { found = await this.#backend.load(id); });
    if (!found) return; // the message says why
    const { earlier, inspection } = this.#state;
    const place = nextPlace(found, null, null) ?? "review";
    this.#turnTo(place, { inspection: found, earlier: earlier ?? inspection, isVisit: true, extra: null });
  };
  /** Point the camera at something else, or go back to the results. */
  photograph = (extra: Kind | null) => this.#turnTo(extra ? "camera-title" : "review", { extra });
  /** Put this inspection aside. The next photo opens a new one. */
  startOver = () => {
    if (this.#busy) return;
    if (!this.#state.earlier) this.#withMemory((memory) => memory.removeItem(SAVED_CASE));
    this.#turnTo("camera-title", { inspection: null, isVisit: false, extra: null });
  };

  /** Pick up changes made elsewhere, without blocking, delaying or replacing what the inspector does. */
  refresh = async () => {
    const shown = this.#state.inspection;
    if (!shown || this.#busy) return;
    const latest = await this.#backend.load(shown.id).catch(() => null); // the next action reports any problem
    const isNewer = latest && latest.last_seq > shown.last_seq;
    if (!isNewer || this.#busy || this.#state.inspection !== shown) return;
    this.#show(asItIsNow(latest, this.#state));
  };

  /** The address of one picture. It is fetched once and kept while its photo is on the page. */
  picture = (captureId: string, subject?: string): Promise<string> => {
    const key = `${captureId} ${subject ?? ""}`;
    const known = this.#pictures.get(key);
    if (known) return known;
    if (this.#state.message === LOST_PICTURE) this.#show({ message: "" }); // the inspector is trying again
    const address = this.#backend.crop(this.#state.inspection?.id ?? "", captureId, subject).then((data) => URL.createObjectURL(data));
    this.#pictures.set(key, address);
    address.catch(() => {
      if (this.#pictures.get(key) !== address) return; // its photo has left the page
      this.#pictures.delete(key);
      this.#show({ message: LOST_PICTURE, isAboutPhoto: false });
    });
    return address;
  };

  #show(changes: Partial<SheetState>) {
    const { photo: before } = this.#state;
    const state = { ...this.#state, ...changes };
    const isBesideItsReading = !state.photo?.captureId || state.photo.captureId === state.inspection?.pending?.id;
    this.#state = isBesideItsReading ? state : { ...state, photo: null };
    this.#watchers.forEach((tell) => tell());
    if (before?.address.startsWith("blob:") && before.address !== this.#state.photo?.address) URL.revokeObjectURL(before.address);
    if (changes.inspection !== undefined) this.#freePictures(changes.inspection);
  }

  /** Show something else without asking the server. */
  #turnTo(place: string, changes: Partial<SheetState>) {
    if (!this.#busy) this.#show({ ...changes, message: "", next: { place } });
  }

  /** Free the pictures of photos that are no longer on the page. */
  #freePictures(now: Inspection | null) {
    const kept = [...(now?.staged ?? []), now?.pending, now?.certificate, now?.part, now?.latest_certificate_attempt].map((capture) => capture?.id);
    for (const [key, address] of this.#pictures) {
      if (kept.includes(key.split(" ")[0])) continue;
      this.#pictures.delete(key);
      address.then((url) => URL.revokeObjectURL(url), () => {});
    }
  }

  /** Show a photo while the server reads it. The first one opens the inspection. */
  async #read(kind: Kind, address: string, send: (id: string) => Promise<Inspection>) {
    this.#show({ photo: { address, captureId: null } });
    await this.#askAboutPartPhotos();
    if (kind === "part" && this.#state.noPartPhotos) throw new Error(this.#state.noPartPhotos);
    const { id } = this.#state.inspection ?? await this.#openCase();
    let now = await send(id);
    if (this.#backend.stageScan && now.pending && !now.certificate && kind !== "certificate") {
      now = await this.#backend.stageScan(id, now.pending.id);
    }
    if (this.#state.isVisit) return now; // the inspection on the desk keeps its place
    // Only now does the new inspection take the place of the last one. A blurry photo must not cost anybody that.
    this.#withMemory((memory) => memory.setItem(SAVED_CASE, id));
    this.#show({ earlier: null });
    return now;
  }

  async #openCase() {
    const opened = await this.#backend.open();
    this.#show({ inspection: opened });
    return opened;
  }

  async #loadSaved(id: string) {
    try {
      return await this.#backend.load(id);
    } catch (error) {
      if (!(error instanceof Refused) || error.status !== NOT_FOUND) throw error;
      this.#withMemory((memory) => memory.removeItem(SAVED_CASE));
      throw new Error("Your last inspection is no longer here. Take a photo to start a new one.", { cause: error });
    }
  }

  async #onCase(button: string, step: (item: Inspection) => Promise<Inspection | void>, extra = this.#state.extra) {
    const item = this.#state.inspection;
    if (item) await this.#perform(button, () => step(item), extra);
  }

  /** Run an action that brings a photo. */
  #onPhoto(button: string, step: () => Promise<Inspection | void>) {
    return this.#perform(button, step, this.#state.extra, true);
  }

  /** Run one action. While it takes a while, its button shows that. `extra` is what the camera looks for afterwards. */
  async #perform(button: string, step: () => Promise<Inspection | void>, extra = this.#state.extra, isAboutPhoto = false) {
    if (this.#busy) return;
    this.#busy = true;
    const before = this.#state.inspection;
    this.#show({ message: "", isAboutPhoto });
    const slow = setTimeout(() => this.#show({ working: button, message: WORKING }), SPINNER_DELAY_MS);
    let changes: Partial<SheetState>;
    try {
      const now = (await step()) ?? before;
      const photo = photoAfter(this.#state.photo, now, before);
      const wanted = now && STAGES_WITH_A_CHOICE.has(now.stage) ? extra : null;
      changes = { inspection: now, extra: wanted, photo, message: "", ...(button && now && afterwards(now, before, wanted)) };
    } catch (error) {
      changes = await this.#afterProblem(error);
    }
    clearTimeout(slow);
    this.#busy = false;
    this.#show({ working: null, isReady: true, ...changes });
  }

  /** After a refused action, show what the server has now, or where to sign in. The first error stays the message. */
  async #afterProblem(error: unknown): Promise<Partial<SheetState>> {
    const { inspection, isAboutPhoto } = this.#state;
    const photo = photoAfter(this.#state.photo, null, null);
    const status = error instanceof Refused ? error.status : 0;
    const message = error instanceof Error ? error.message : String(error);
    if (status === SIGN_IN_NEEDED) return { message, photo, isAboutPhoto: false, next: { place: "token" } };
    if (!inspection || SIGN_IN_ERRORS.has(status)) return { message, photo };
    const latest = await this.#backend.load(inspection.id).catch(() => null); // the inspector already gets the first error
    if (!latest) return { message, photo };
    const isBadPhoto = isAboutPhoto && status === NOT_USABLE;
    const reason = isBadPhoto ? withAdvice(message, subjectOf(this.#state), latest) : message;
    return { message: reason, photo, ...asItIsNow(latest, this.#state) };
  }

  /** Ask once whether photos of the part can be checked here. The answer needs the operator's sign-in. */
  async #askAboutPartPhotos() {
    if (this.#state.noPartPhotos === null) this.#show({ noPartPhotos: await this.#backend.whyNoPartPhotos() });
  }

  /** Use the browser's storage. When it is switched off, the case is only forgotten once the page closes. */
  #withMemory<Found>(action: (memory: ReturnType<Backend["memory"]>) => Found): Found | null {
    try {
      return action(this.#backend.memory());
    } catch {
      return null;
    }
  }
}
