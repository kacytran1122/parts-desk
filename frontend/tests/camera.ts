// A camera for tests. The simulated browser has none, and it can neither play a video nor draw a picture.
import { act, fireEvent, screen } from "@testing-library/react";
import { vi } from "vitest";

const PICTURE = { width: 1600, height: 1200 }; // what the camera sees
const PLACE = { width: 400, height: 200 }; // its place on the page, which is wider: the top and the bottom are cut off

type Wishes = MediaStreamConstraints & { video: { deviceId?: { exact: string } } };

/** Connect cameras with these names. `refusal` is the browser's name for a problem, such as NotAllowedError. */
export function connectCameras(names = ["Back Camera"], refusal = "") {
  const running = new Set<EventTarget>();
  const drawn: number[][] = [];
  const problem = { name: refusal };
  const start = async (wishes: Wishes) => {
    if (problem.name) throw new DOMException("The browser's own words", problem.name);
    const settings = { deviceId: wishes.video.deviceId?.exact ?? "camera-0" };
    const track = Object.assign(new EventTarget(), { getSettings: () => settings, stop: () => void running.delete(track) });
    running.add(track);
    return { getTracks: () => [track], getVideoTracks: () => [track] };
  };
  const getUserMedia = vi.fn<(wishes: Wishes) => Promise<object>>(start);
  const devices = [
    { kind: "audioinput", label: "Microphone", deviceId: "microphone" },
    ...names.map((label, place) => ({ kind: "videoinput", label, deviceId: `camera-${place}` })),
  ];
  Object.defineProperty(navigator, "mediaDevices", { configurable: true, value: { getUserMedia, enumerateDevices: async () => devices } });
  vi.spyOn(HTMLVideoElement.prototype, "videoWidth", "get").mockReturnValue(PICTURE.width);
  vi.spyOn(HTMLVideoElement.prototype, "videoHeight", "get").mockReturnValue(PICTURE.height);
  vi.spyOn(Element.prototype, "clientWidth", "get").mockReturnValue(PLACE.width);
  vi.spyOn(Element.prototype, "clientHeight", "get").mockReturnValue(PLACE.height);
  const pen = { drawImage: (_: unknown, ...numbers: number[]) => void drawn.push(numbers) };
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(pen as unknown as null);
  const toBlob = vi.spyOn(HTMLCanvasElement.prototype, "toBlob")
    .mockImplementation((done, type) => done(new Blob(["a photo"], { type })));
  return {
    getUserMedia, running, drawn, problem, toBlob, start,
    /** The first picture of the camera arrives on the page. */
    showPicture: () => act(async () => void fireEvent.loadedData(document.querySelector("video")!)),
  };
}

export const shutter = () => screen.getByRole("button", { name: /^Take a photo of/ });

/** The page disappears behind another one, or comes back. */
export async function turnPage(state: "hidden" | "visible") {
  vi.spyOn(document, "visibilityState", "get").mockReturnValue(state);
  await act(async () => void fireEvent(document, new Event("visibilitychange")));
}
