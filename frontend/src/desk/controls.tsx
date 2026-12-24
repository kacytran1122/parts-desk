import { type ChangeEvent, type ReactNode, useRef } from "react";
import type { Kind } from "../backends/types";
import { useSheet, useSheetState } from "./sheet";

interface ActionProps {
  id: string;
  onPress: () => void;
  children: ReactNode;
  quiet?: boolean;
  disabled?: boolean;
}

/** A button that shows when its action takes a while. */
export function Action({ id, onPress, children, quiet = false, disabled = false }: ActionProps) {
  const isWorking = useSheetState().working === id;
  return (
    <button id={id} type="button" className={quiet ? "cta-quiet" : "cta"} disabled={disabled}
      data-working={isWorking || undefined} onClick={onPress}>
      {children}
    </button>
  );
}

/** A button that opens the file picker. The picker stays closed while another photo is being read. */
export function Upload({ id, kind, children, disabled = false }: { id: string; kind: Kind; children: ReactNode; disabled?: boolean }) {
  const sheet = useSheet();
  const picker = useRef<HTMLInputElement>(null);
  const pick = () => {
    if (!sheet.isBusy) picker.current?.click();
  };
  const send = ({ target }: ChangeEvent<HTMLInputElement>) => {
    const photo = target.files?.[0];
    target.value = ""; // so that the same photo can be picked again
    if (photo) void sheet.upload(id, kind, photo);
  };
  return (
    <>
      <Action id={id} quiet disabled={disabled} onPress={pick}>{children}</Action>
      <input ref={picker} type="file" accept="image/png,image/jpeg" hidden onChange={send} />
    </>
  );
}
