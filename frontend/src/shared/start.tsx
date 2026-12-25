import { type ReactNode, StrictMode } from "react";
import { hydrateRoot } from "react-dom/client";

/** React continues with the page that it has written ahead, see ahead.tsx. */
export function start(page: ReactNode): void {
  hydrateRoot(document.getElementById("root")!, <StrictMode>{page}</StrictMode>);
}
