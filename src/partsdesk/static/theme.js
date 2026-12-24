"use strict";

// Applies the kept choice between the light and the dark look. Both pages load this file before anything is painted.
// The switch that changes the choice is in src/shared/theme.ts.
try {
  document.documentElement.classList.toggle("dark", localStorage.getItem("parts-desk-theme") === "dark");
} catch {
  // This browser keeps nothing, so the page stays light.
}
