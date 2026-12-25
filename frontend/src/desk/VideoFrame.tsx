import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";

export function VideoFrame({ file, cancel, submit }: { file: File; cancel: () => void; submit: (photo: Blob) => void }) {
  const modal = useRef<HTMLDialogElement>(null);
  const player = useRef<HTMLVideoElement>(null);
  const [ready, setReady] = useState(false);
  const [error, setError] = useState(false);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    const dialog = modal.current!;
    const video = player.current!;
    const url = URL.createObjectURL(file);
    video.src = url;
    dialog.showModal();
    return () => {
      dialog.close();
      video.removeAttribute("src");
      video.load();
      URL.revokeObjectURL(url);
    };
  }, [file]);

  const capture = () => {
    const video = player.current;
    if (!video || video.seeking || video.readyState < 2 || !video.videoWidth || busy) return;
    video.pause();
    setBusy(true);
    const frame = document.createElement("canvas");
    const scale = Math.min(1, 2048 / Math.max(video.videoWidth, video.videoHeight));
    frame.width = Math.round(video.videoWidth * scale);
    frame.height = Math.round(video.videoHeight * scale);
    try {
      const context = frame.getContext("2d");
      if (!context) throw new Error();
      context.drawImage(video, 0, 0, frame.width, frame.height);
      frame.toBlob((photo) => {
        if (!modal.current?.open) return;
        if (photo) submit(photo);
        else setError(true);
      }, "image/jpeg", 0.94);
    } catch {
      setError(true);
    }
  };

  return createPortal(
    <dialog className="frame-picker" ref={modal} aria-labelledby="frame-title" onCancel={cancel}>
      <h2 id="frame-title">Choose a clear frame</h2>
      <video ref={player} controls muted playsInline preload="auto" hidden={error}
        onLoadedData={() => setReady(true)} onSeeking={() => setReady(false)}
        onSeeked={() => setReady(true)} onError={() => { if (player.current?.hasAttribute("src")) setError(true); }} />
      {error ? <p role="alert">Cannot read this video. Try an MP4 or a photo.</p>
        : <p className="sub">Only the selected frame is sent for analysis.</p>}
      <div className="buttons">
        {!error && <button type="button" className="cta" disabled={!ready || busy} onClick={capture}>Scan this frame</button>}
        <button type="button" className="cta-quiet" onClick={cancel}>Cancel</button>
      </div>
    </dialog>, document.body);
}
