import { createContext, useEffect, useRef } from "react";

export interface Enlargement {
  title: string;
  description: string;
  address: string;
  /** A long strip keeps its height and scrolls sideways, because fitted to a phone it would stay tiny. */
  isStrip: boolean;
}

/** Opens a picture large. */
export const EnlargeContext = createContext<(picture: Enlargement) => void>(() => {});

/** The dialog for a large picture. It stays on the page, because closing it gives the focus back to the picture. */
export function Enlarged({ picture, onClose }: { picture: Enlargement | null; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    if (picture && !dialog.current?.open) dialog.current?.showModal();
  }, [picture]);
  return (
    <dialog id="enlarged" ref={dialog} aria-labelledby="enlarged-title" closedby="any" data-strip={picture?.isStrip || undefined} onClose={onClose}>
      <div className="bar">
        <h2 id="enlarged-title">{picture?.title}</h2>
        <button id="enlarged-close" className="cta-quiet" type="button" onClick={() => dialog.current?.close()}>Close</button>
      </div>
      {/* A keyboard needs the focus here to scroll. */}
      {/* oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex */}
      <div className="enlarged-view" tabIndex={0} role="group" aria-labelledby="enlarged-title">
        <img id="enlarged-picture" src={picture?.address} alt={picture?.description ?? ""} />
      </div>
      <p className="sub swipe">Scroll sideways to see the whole strip.</p>
    </dialog>
  );
}
