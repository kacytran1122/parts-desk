// What jsdom leaves out of a browser, as far as these pages need it.
import { cleanup } from "@testing-library/react";
import { afterEach, beforeEach, expect, vi } from "vitest";

let made = 0;
URL.createObjectURL = () => {
  made += 1;
  return `blob:picture-${made}`;
};
URL.revokeObjectURL = () => {};
Element.prototype.scrollIntoView = () => {};

// A dialog gives the focus back to where it was when it opened.
const openedFrom = new WeakMap<HTMLDialogElement, Element | null>();
HTMLDialogElement.prototype.showModal = function showModal() {
  openedFrom.set(this, document.activeElement);
  this.open = true;
};
HTMLDialogElement.prototype.close = function close() {
  this.open = false;
  const before = openedFrom.get(this);
  if (before instanceof HTMLElement) before.focus();
  this.dispatchEvent(new Event("close"));
};

// React reports its problems on the console only. Here each of them fails the test.
beforeEach(() => {
  vi.spyOn(console, "error").mockImplementation(() => {});
});
afterEach(() => {
  cleanup();
  expect(takeProblems()).toEqual([]);
});

/** What React has reported since the last time. A test that expects a report takes it itself. */
export function takeProblems() {
  const problems = [...vi.mocked(console.error).mock.calls];
  vi.mocked(console.error).mockClear();
  return problems;
}
