// Gives every component of the page its worksheet, without handing it down from one to the next.
import { createContext, useContext, useSyncExternalStore } from "react";
import type { SheetState, Worksheet } from "./worksheet";

export const SheetContext = createContext<Worksheet | null>(null);

export function useSheet(): Worksheet {
  const sheet = useContext(SheetContext);
  if (!sheet) throw new Error("This component needs a worksheet around it.");
  return sheet;
}

/** What the worksheet shows now. The component is drawn again whenever that changes. */
export function useSheetState(): SheetState {
  const sheet = useSheet();
  return useSyncExternalStore(sheet.subscribe, sheet.state, sheet.state);
}
