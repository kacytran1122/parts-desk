// What the worksheet knows about an inspection, and what it can ask for.
// report.py writes these answers on the server. On the public site, cases.ts gives them in the same shape.

export type Kind = "tag" | "certificate" | "part";
export type Stage =
  | "awaiting_tag" | "confirming_tag" | "awaiting_certificate" | "confirming_certificate"
  | "review_ready" | "confirming_part" | "closed";

export interface Values {
  part: string | null;
  serial: string | null;
  description: string | null;
}

/** What one agent says about a photo. */
export interface AgentFinding {
  subject: string;
  claim: string;
  value: string | null;
  confidence: number | null;
  source: string;
  text: string[];
  has_crop: boolean;
}

export interface Capture {
  id: string;
  kind: Kind;
  source: string;
  raw: Values;
  confirmed: Values | null;
  visibility: string | null;
  reason: string;
  observations: string[];
  original_sha256: string;
  crop_sha256: string | null;
  has_crop: boolean;
  /** Only the server has agents. */
  agent_findings?: AgentFinding[];
}

/** What an official text says about something, in our own words, and where to read it. */
export interface Reference {
  title: string;
  text: string;
  source: string;
  url: string;
}

/** One thing for the inspector to settle, and what each side says. */
export interface Point {
  subject: string;
  statement: string;
  sides: { who: string; value: string }[];
  reference: Reference | null;
}

export interface Judgement {
  summary: string;
  disagreements: Point[];
  open_questions: Point[];
}

export interface Task {
  name: string;
  title: string;
  reason: string;
  who: string;
  status: "done" | "next" | "open";
  /** What the camera has to show for this task. */
  photo: Kind | null;
  reference: Reference | null;
}

export interface Plan {
  goal: string;
  /** How to take a better photo, once several of them have failed. */
  advice: string | null;
  tasks: Task[];
}

/** An inspection in which the same part was on the desk before. */
export interface EarlierCase {
  id: string;
  /** In seconds, as a server counts them. */
  opened_at: number;
  review_status: string;
}

/** Where to look closely before confirming a reading. */
export interface Hint {
  subject: string;
  text: string;
}

export interface HistoryEvent {
  seq: number;
  at: number;
  type: string;
  from_stage: Stage | null;
  to_stage: Stage | null;
  detail: string;
}

export interface Rule {
  id: string;
  version: number;
  scope: string;
  source_url: string;
}

export interface Inspection {
  id: string;
  stage: Stage;
  review_status: string;
  pending: Capture | null;
  staged?: Capture[];
  tag: Capture | null;
  certificate: Capture | null;
  latest_certificate_attempt: Capture | null;
  findings: { check: string; result: string }[];
  rule: Rule;
  issuer_draft: string | null;
  last_seq: number;
  events: HistoryEvent[];
  /** Only the server checks parts, and has a judge and a planner. */
  part?: Capture | null;
  judge?: Judgement | null;
  plan?: Plan | null;
  hints?: Hint[];
  seen_before?: EarlierCase[];
}

export interface Corrections {
  part?: string;
  serial?: string;
}

/** Where cases are kept. The app asks its server, and the public site keeps them in the browser. */
export interface Backend {
  stageScan?: (id: string, captureId: string) => Promise<Inspection>;
  confirmReview?: (id: string, captureId: string, tag: Corrections, certificate: Corrections) => Promise<Inspection>;
  needsToken: boolean;
  /** What a visitor should know before starting. */
  notice: string;
  memory: () => Pick<Storage, "getItem" | "setItem" | "removeItem">;
  signIn: (token: string) => void;
  /** Why photos of the part cannot be checked here. Empty when they can. */
  whyNoPartPhotos: () => Promise<string>;
  open: () => Promise<Inspection>;
  load: (id: string) => Promise<Inspection>;
  takeSample: (id: string, name: string) => Promise<Inspection>;
  upload: (id: string, kind: Kind, photo: Blob) => Promise<Inspection>;
  confirm: (id: string, captureId: string, corrections: Corrections) => Promise<Inspection>;
  retake: (id: string, captureId: string) => Promise<Inspection>;
  close: (id: string) => Promise<Inspection>;
  /** The picture behind one finding, or the photo's main picture when no subject is given. */
  crop: (id: string, captureId: string, subject?: string) => Promise<Blob>;
  report: (id: string) => Promise<Blob>;
}
