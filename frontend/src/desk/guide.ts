const NAVBAR_SPACE_PX = 100;

/** Show the whole card, together with the progress steps when they are above it and both fit on the screen. */
function bringIntoView(card: Element) {
  const steps = document.getElementById("steps");
  const { top, bottom } = card.getBoundingClientRect();
  const stepsTop = steps?.getBoundingClientRect().top ?? top;
  const fits = (height: number) => height + NAVBAR_SPACE_PX <= window.innerHeight;
  if (steps && stepsTop < top && fits(bottom - stepsTop)) steps.scrollIntoView({ block: "start" });
  else card.scrollIntoView({ block: fits(bottom - top) ? "center" : "start" });
}

/** Lead the inspector to the place that needs them next, and take the keyboard focus there. */
export function leadTo(place: string) {
  const target = document.getElementById(place);
  if (!target) return;
  const fold = target.closest("details");
  if (fold) fold.open = true;
  bringIntoView(target.closest("section") ?? target);
  target.focus({ preventScroll: true });
}
