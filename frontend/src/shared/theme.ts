// The light and the dark look. public/theme.js applies a kept choice before React has started.
const CHOICE = "parts-desk-theme";
const watchers = new Set<() => void>();

export const isDark = (): boolean => document.documentElement.classList.contains("dark");

export function setDark(dark: boolean): void {
  document.documentElement.classList.toggle("dark", dark);
  try {
    localStorage.setItem(CHOICE, dark ? "dark" : "light");
  } catch {
    // This browser keeps nothing. Then the choice lasts until the page closes.
  }
  watchers.forEach((tell) => tell());
}

export function watchTheme(watcher: () => void): () => void {
  watchers.add(watcher);
  return () => void watchers.delete(watcher);
}
