import { type ReactNode, StrictMode } from "react";
import { createRoot, hydrateRoot } from "react-dom/client";

/** React takes over the page that was built ahead. `npm run dev` builds nothing ahead, so there it starts from zero. */
export function start(page: ReactNode): void {
  const root = document.getElementById("root")!;
  const checked = <StrictMode>{page}</StrictMode>;
  if (root.firstElementChild) hydrateRoot(root, checked);
  else createRoot(root).render(checked);
}
