// The live camera. It runs only while its picture is on the page.
import { type RefObject, useEffect, useRef, useState, useSyncExternalStore } from "react";

export type Problem = "blocked" | "missing" | "busy" | "stopped" | "unsupported";
export type CameraState = "starting" | "live" | Problem;

/** Small print needs many pixels. A camera that has fewer gives what it has. */
const SIZE = { width: { ideal: 2560 }, height: { ideal: 1920 } };
const JPEG_QUALITY = 0.9;
const LOST_PHOTO = "The photo could not be taken. Try again.";
/** The browser's names for what went wrong. After any other, trying again can help. */
const PROBLEMS: Record<string, Problem> = {
  NotAllowedError: "blocked", SecurityError: "blocked", NotFoundError: "missing", OverconstrainedError: "missing",
};

export interface Camera {
  state: CameraState;
  /** For the video element: where the picture goes, and what to call when the first one is there. */
  video: RefObject<HTMLVideoElement | null>;
  onPicture: () => void;
  /** All cameras of this device, as soon as one of them runs. */
  devices: MediaDeviceInfo[];
  deviceId: string;
  choose: (deviceId: string) => void;
  retry: () => void;
  takePhoto: () => Promise<Blob>;
}

const isInFront = () => document.visibilityState === "visible";
function watchPage(tell: () => void) {
  document.addEventListener("visibilitychange", tell);
  return () => document.removeEventListener("visibilitychange", tell);
}

/** On a phone, the camera on its back comes first. */
const open = (deviceId: string) =>
  navigator.mediaDevices.getUserMedia({ video: { ...(deviceId ? { deviceId: { exact: deviceId } } : { facingMode: "environment" }), ...SIZE } });

/** What the inspector sees, as a JPEG with all the pixels that the camera has there. */
async function photoOf(video: HTMLVideoElement): Promise<Blob> {
  const { videoWidth, videoHeight, clientWidth, clientHeight } = video;
  const scale = Math.max(clientWidth / videoWidth, clientHeight / videoHeight); // the picture fills its place, see camera.css
  const [width, height] = [Math.round(clientWidth / scale), Math.round(clientHeight / scale)];
  const canvas = Object.assign(document.createElement("canvas"), { width, height });
  const pen = canvas.getContext("2d");
  pen?.drawImage(video, (videoWidth - width) / 2, (videoHeight - height) / 2, width, height, 0, 0, width, height);
  const photo = pen && await new Promise<Blob | null>((done) => canvas.toBlob(done, "image/jpeg", JPEG_QUALITY));
  if (!photo) throw new Error(LOST_PHOTO);
  return photo;
}

/** Runs the camera while it is wanted and the page is in front. */
export function useCamera(isWanted: boolean): Camera {
  const video = useRef<HTMLVideoElement>(null);
  const [state, setState] = useState<CameraState>("starting");
  const [order, setOrder] = useState({ deviceId: "" }); // a new object starts the camera again
  const [found, setFound] = useState<Pick<Camera, "devices" | "deviceId">>({ devices: [], deviceId: "" });
  const isOn = useSyncExternalStore(watchPage, isInFront, () => true) && isWanted;

  useEffect(() => {
    const screen = video.current;
    if (!isOn || !screen) return undefined;
    let isOver = false;
    let stop = () => {};
    const tell = (next: CameraState) => {
      if (!isOver) setState(next);
    };
    const start = async () => {
      if (!navigator.mediaDevices) return tell("unsupported");
      const stream = await open(order.deviceId);
      stop = () => stream.getTracks().forEach((track) => track.stop());
      if (isOver) return stop(); // the page went on while the browser was still asking for permission
      const [track] = stream.getVideoTracks();
      track?.addEventListener("ended", () => tell("stopped"));
      screen.srcObject = stream;
      const devices = await navigator.mediaDevices.enumerateDevices().catch(() => []); // then there is only no choice
      if (!isOver) setFound({ devices: devices.filter(({ kind }) => kind === "videoinput"), deviceId: track?.getSettings().deviceId ?? "" });
    };
    start().catch((error: Error) => tell(PROBLEMS[error.name] ?? "busy"));
    return () => {
      isOver = true;
      stop();
      screen.srcObject = null;
      setState("starting");
    };
  }, [isOn, order]);

  return {
    ...found, state, video,
    deviceId: order.deviceId || found.deviceId, // also while the chosen one does not start, so that another can be chosen
    onPicture: () => setState("live"),
    choose: (deviceId) => setOrder({ deviceId }),
    retry: () => setOrder({ deviceId: state === "missing" ? "" : order.deviceId }), // perhaps another one is there
    takePhoto: () => photoOf(video.current!),
  };
}
