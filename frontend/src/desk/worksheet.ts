// What the worksheet knows and does. The components only show it.
// One action runs at a time, and afterwards the page shows the case as the server has it.
import { Refused } from "../backends/answer";
import type { Backend, Corrections, Inspection, Kind, Stage } from "../backends/types";

const SAVED_CASE = "parts-desk-2-case";
const WORKING = "Working on it…";
const LOST_PICTURE = "A picture could not be loaded. Press it to try again.";
const SPINNER_DELAY_MS = 180;
const DOWNLOAD_TIME_MS = 1000;
const SIGN_IN_ERRORS = new Set([401, 429]);
const NOT_FOUND = 404;
/** The heading to continue from after each step. */
const NEXT_HEADING: Partial<Record<Stage, string>> = {
  awaiting_tag: "tag-title", awaiting_certificate: "cert-title", review_ready: "review", closed: "review",
};

export interface SheetState {
  inspection: Inspection | null;
  /** What the status line says. */
  message: string;
  /** The id of the button that is taking a while. Empty when the page itself started the work. */
  working: string | null;
  /** Why parts cannot be checked here. Empty when they can, null until the server was asked. */
  noPartPhotos: string | null;
  /** Where the inspector continues, by element id. A new object after every step that leads somewhere. */
  next: { place: string } | null;
}

function nextPlace(now: Inspection, earlier: Inspection | null): string | undefined {
  if (now.pending && now.pending.id !== earlier?.pending?.id) return "candidate";
  if (now.id === earlier?.id && now.stage === earlier.stage) return undefined;
  if (earlier?.stage !== "confirming_part" || now.stage !== "review_ready") return NEXT_HEADING[now.stage];
  // A rejected photo of the part leads back to its own card.
  return now.part?.id === earlier.pending?.id ? "judge-title" : "part-title";
}

/** What follows from the inspector's own action: where to continue, and why a photo cannot be used. */
function afterwards(now: Inspection, earlier: Inspection | null): Partial<SheetState> {
  const place = nextPlace(now, earlier);
  // A certificate photo that cannot be used changes little on the page, so say what is wrong with it.
  const attempt = now.latest_certificate_attempt;
  const rejected = attempt?.visibility === "retake" && attempt.id !== earlier?.latest_certificate_attempt?.id;
  return { message: rejected ? `That photo cannot be used. ${attempt.reason}` : "", ...(place && { next: { place } }) };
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
  #state: SheetState = { inspection: null, message: "", working: null, noPartPhotos: null, next: null };
  #busy = false;

  constructor(backend: Backend) {
    this.#backend = backend;
  }

  readonly state = (): SheetState => this.#state;
  readonly subscribe = (watcher: () => void) => {
    this.#watchers.add(watcher);
    return () => void this.#watchers.delete(watcher);
  };
  get isBusy(): boolean {
    return this.#busy;
  }

  open = () => this.#perform("new", async () => {
    await this.#askAboutPartPhotos();
    const opened = await this.#backend.open();
    this.#withMemory((memory) => memory.setItem(SAVED_CASE, opened.id));
    return opened;
  });

  takeSample = (button: string, name: string) => this.#onCase(button, ({ id }) => this.#backend.takeSample(id, name));
  upload = (button: string, kind: Kind, photo: Blob) => this.#onCase(button, ({ id }) => this.#backend.upload(id, kind, photo));
  confirm = (captureId: string, corrections: Corrections) =>
    this.#onCase("confirm", ({ id }) => this.#backend.confirm(id, captureId, corrections));
  retake = (captureId: string) => this.#onCase("retake", ({ id }) => this.#backend.retake(id, captureId));
  close = () => this.#onCase("close", ({ id }) => this.#backend.close(id));
  exportReport = () => this.#onCase("export", async ({ id }) => saveAs(`parts-desk-${id}.json`, await this.#backend.report(id)));

  signIn = (token: string) => this.#backend.signIn(token);

  /** Open the inspection that was on this page before it was closed. */
  restore = () => this.#perform("", async () => {
    const id = this.#withMemory((memory) => memory.getItem(SAVED_CASE));
    if (!id) return undefined;
    await this.#askAboutPartPhotos();
    try {
      return await this.#backend.load(id);
    } catch (error) {
      if (!(error instanceof Refused) || error.status !== NOT_FOUND) throw error;
      this.#withMemory((memory) => memory.removeItem(SAVED_CASE));
      throw new Error("Your last inspection is no longer here. Start a new one.", { cause: error });
    }
  });

  /** Pick up changes made elsewhere, without blocking, delaying or replacing what the inspector does. */
  refresh = async () => {
    const shown = this.#state.inspection;
    if (!shown || this.#busy) return;
    const latest = await this.#backend.load(shown.id).catch(() => null); // the next action reports any problem
    const isNewer = latest && latest.last_seq > shown.last_seq;
    if (!isNewer || this.#busy || this.#state.inspection !== shown) return;
    this.#show({ inspection: latest });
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
      this.#show({ message: LOST_PICTURE });
    });
    return address;
  };

  #show(changes: Partial<SheetState>) {
    this.#state = { ...this.#state, ...changes };
    this.#watchers.forEach((tell) => tell());
    if (changes.inspection) this.#freePictures(changes.inspection);
  }

  /** Free the pictures of photos that are no longer on the page. */
  #freePictures({ pending, certificate, part, latest_certificate_attempt: attempt }: Inspection) {
    const kept = [pending, certificate, part, attempt].map((capture) => capture?.id);
    for (const [key, address] of this.#pictures) {
      if (kept.includes(key.split(" ")[0])) continue;
      this.#pictures.delete(key);
      address.then((url) => URL.revokeObjectURL(url), () => {});
    }
  }

  async #onCase(button: string, step: (item: Inspection) => Promise<Inspection | void>) {
    const item = this.#state.inspection;
    if (item) await this.#perform(button, () => step(item));
  }

  /** Run one action. While it takes a while, its button shows that. */
  async #perform(button: string, step: () => Promise<Inspection | void>) {
    if (this.#busy) return;
    this.#busy = true;
    const earlier = this.#state.inspection;
    this.#show({ message: "" });
    const slow = setTimeout(() => this.#show({ working: button, message: WORKING }), SPINNER_DELAY_MS);
    let changes: Partial<SheetState>;
    try {
      const now = (await step()) ?? earlier;
      changes = { inspection: now, message: "", ...(button && now && afterwards(now, earlier)) };
    } catch (error) {
      changes = { ...await this.#serverState(error), message: error instanceof Error ? error.message : String(error) };
    }
    clearTimeout(slow);
    this.#busy = false;
    this.#show({ working: null, ...changes });
  }

  /** After a refused action, show what the server has now. The first error stays the message. */
  async #serverState(error: unknown): Promise<Partial<SheetState>> {
    const { inspection } = this.#state;
    if (!inspection || (error instanceof Refused && SIGN_IN_ERRORS.has(error.status))) return {};
    const latest = await this.#backend.load(inspection.id).catch(() => null); // the inspector already gets the first error
    return latest ? { inspection: latest } : {};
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
