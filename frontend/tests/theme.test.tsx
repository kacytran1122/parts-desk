// The light and the dark look. public/theme.js applies a kept choice before the page is painted, and the switch changes it.
import { act, cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { readFileSync } from "node:fs";
import { runInNewContext } from "node:vm";
import { beforeEach, expect, test, vi } from "vitest";
import { ThemeSwitch } from "../src/shared/ThemeSwitch";

const beforeThePaint = readFileSync("public/theme.js", "utf8");
const isDark = () => document.documentElement.classList.contains("dark");
const isPressed = () => screen.getByRole("button", { name: "Dark theme" }).getAttribute("aria-pressed");
const press = () => userEvent.click(screen.getByRole("button", { name: "Dark theme" }));

/** Open a page of the site in the same browser. */
function openPage() {
  cleanup();
  document.documentElement.className = "";
  runInNewContext(beforeThePaint, { document, get localStorage() { return localStorage; } });
  const darkAtOnce = isDark();
  render(<ThemeSwitch />);
  return darkAtOnce;
}

beforeEach(() => localStorage.clear());

test("a page is light until a person asks for the dark theme", () => {
  expect(openPage()).toBe(false);
  expect(isPressed()).toBe("false");
});

test("the switch changes the theme, says which one is on, and the next page has it before the first paint", async () => {
  openPage();
  await press();
  expect([isDark(), isPressed()]).toEqual([true, "true"]);
  expect(openPage(), "the next page is dark before React has started").toBe(true);
  expect(isPressed()).toBe("true");
  await press();
  expect([isDark(), isPressed()]).toEqual([false, "false"]);
  expect(openPage()).toBe(false);
});

test("the switch still works in a browser that keeps nothing", async () => {
  vi.spyOn(globalThis, "localStorage", "get").mockImplementation(() => { throw new Error("The browser's storage is switched off."); });
  openPage();
  await act(press);
  expect([isDark(), isPressed()]).toEqual([true, "true"]);
});
