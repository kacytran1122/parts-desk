import { useSyncExternalStore } from "react";
import { isDark, setDark, watchTheme } from "./theme";

const lightUntilReactStarts = () => false;

export function ThemeSwitch() {
  const dark = useSyncExternalStore(watchTheme, isDark, lightUntilReactStarts);
  return (
    <button className="theme-switch" id="theme" type="button" aria-label="Dark theme" aria-pressed={dark} onClick={() => setDark(!dark)}>
      <svg viewBox="0 0 24 24" aria-hidden="true">
        <circle cx="12" cy="12" r="8.5" fill="none" stroke="currentColor" strokeWidth="2.2" />
        <path d="M12 6.8v10.4a5.2 5.2 0 0 0 0-10.4z" fill="currentColor" />
      </svg>
    </button>
  );
}
