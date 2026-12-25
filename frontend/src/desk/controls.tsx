import { type ChangeEvent, type ReactNode, useRef, useState } from "react";
import { VideoFrame } from "./VideoFrame";
import type { Kind } from "../backends/types";
import { useSheet, useSheetState } from "./sheet";

interface ActionProps {
  id: string;
  children: ReactNode;
  onPress?: () => void;
  /** The id of a list that this button opens. */
  opens?: string;
  quiet?: boolean;
  disabled?: boolean;
}

/** A button that shows when its action takes a while. */
export function Action({ id, children, onPress, opens, quiet = false, disabled = false }: ActionProps) {
  const isWorking = useSheetState().working === id;
  return (
    <button id={id} type="button" className={quiet ? "cta-quiet" : "cta"} disabled={disabled} popoverTarget={opens}
      data-working={isWorking || undefined} onClick={onPress}>
      {children}
    </button>
  );
}

/** A small drawing beside the words of a button. */
export function Icon({ lines }: { lines: string }) {
  return <svg className="icon" viewBox="0 0 24 24" aria-hidden="true"><path d={lines} /></svg>;
}

/** A button that opens the file picker. The picker stays closed while another photo is being read. */
export function Upload({ kind, children }: { kind: Kind; children: ReactNode }) {
  const sheet = useSheet();
  const [clip, setClip] = useState<{ file: File; id?: string } | null>(null);
  const { inspection, isReady, working } = useSheetState();
  const owner = useRef<string | undefined>(undefined);
  const picker = useRef<HTMLInputElement>(null);
  const wanted = useRef(kind); // what the picker was opened for, because another tab may go on in the meantime
  const pick = () => {
    if (!sheet.isBusy) picker.current?.click();
  };
  const send = ({ target }: ChangeEvent<HTMLInputElement>) => {
    const photo = target.files?.[0];
    target.value = ""; // so that the same photo can be picked again
    if (photo && sheet.quick && (photo.type.startsWith("video/") || /[.](mp4|mov|webm|m4v|avi|mkv)$/i.test(photo.name))) {
      if (owner.current === inspection?.id && wanted.current === kind) setClip({ file: photo, id: inspection?.id });
      return;
    }
    if (photo) void sheet.upload("upload", wanted.current, photo);
  };
  return (
    <>
      {clip && clip.id === inspection?.id &&
        <VideoFrame file={clip.file} cancel={() => setClip(null)} submit={(photo) => {
          setClip(null);
          void sheet.upload("upload", kind, photo);
        }} />}
      <Action id="upload" quiet disabled={sheet.quick && (!isReady || working !== null)} onPress={pick}>{children}</Action>
      <input ref={picker} type="file" accept={sheet.quick ? "image/png,image/jpeg,video/*" : "image/png,image/jpeg"} hidden onClick={() => { wanted.current = kind; owner.current = inspection?.id; }} onChange={send} />
    </>
  );
}
