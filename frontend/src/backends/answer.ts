const CUT_OFF = "The answer from the server was cut off. Try again.";
const UNREACHABLE = "The server cannot be reached. Check your connection, then try again.";

/** The server understood and said no. The status is the one of its HTTP answer. */
export class Refused extends Error {
  readonly status: number;

  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

/** Like fetch, but with our words for a lost connection. Each browser has its own, such as "Failed to fetch". */
export async function ask(path: string, request?: RequestInit): Promise<Response> {
  return fetch(path, request).catch((cause: unknown) => { throw new Error(UNREACHABLE, { cause }); });
}

/** Read an answer in JSON. `refusal` is what to say when the server gives no reason of its own. */
export async function answerOf<Answer>(response: Response, refusal: string): Promise<Answer> {
  const result = await response.json().catch(() => null);
  if (!response.ok) throw new Refused(typeof result?.detail === "string" ? result.detail : refusal, response.status);
  if (!result) throw new Error(CUT_OFF);
  return result;
}

/** Read an answer that is a file, such as a picture. `refusal` is what to say when the server sends none. */
export async function fileOf(response: Response, refusal: string): Promise<Blob> {
  if (!response.ok) throw new Refused(refusal, response.status);
  return response.blob().catch((cause: unknown) => { throw new Error(CUT_OFF, { cause }); });
}
