import { fireEvent, render, screen } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import { VideoFrame } from "../src/desk/VideoFrame";

function openClip() {
  vi.spyOn(HTMLMediaElement.prototype, "load").mockImplementation(() => {});
  vi.spyOn(HTMLMediaElement.prototype, "pause").mockImplementation(() => {});
  const submit = vi.fn<(photo: Blob) => void>();
  const cancel = vi.fn<() => void>();
  render(<VideoFrame file={new File(["clip"], "clip.mp4")} submit={submit} cancel={cancel} />);
  const video = document.querySelector("video")!;
  Object.defineProperties(video, { readyState: { value: 3 }, videoWidth: { value: 4096 }, videoHeight: { value: 2048 } });
  return { submit, cancel, video };
}

test("video stays local until a decoded frame is selected", () => {
  const { submit, video } = openClip();
  const drawImage = vi.fn<CanvasRenderingContext2D["drawImage"]>();
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({ drawImage } as unknown as null);
  const jpeg = new Blob(["frame"], { type: "image/jpeg" });
  vi.spyOn(HTMLCanvasElement.prototype, "toBlob").mockImplementation((send) => send(jpeg));
  const scan = screen.getByText("Scan this frame");
  fireEvent.loadedData(video);
  fireEvent.seeking(video);
  fireEvent.click(scan);
  expect(submit).not.toHaveBeenCalled();
  fireEvent.seeked(video);
  fireEvent.click(scan);
  expect(drawImage).toHaveBeenCalledWith(video, 0, 0, 2048, 1024);
  expect(submit).toHaveBeenCalledWith(jpeg);
});

test("unsupported video allows cancelling without sending the file", () => {
  const { cancel, submit, video } = openClip();
  fireEvent.error(video);
  expect(screen.queryByText("Scan this frame")).toBeNull();
  fireEvent.click(screen.getByText("Cancel"));
  expect(cancel).toHaveBeenCalledOnce();
  expect(submit).not.toHaveBeenCalled();
});
