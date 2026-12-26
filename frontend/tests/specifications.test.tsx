import { render, screen } from "@testing-library/react";
import { expect, test } from "vitest";
import { CatalogLookup, Specifications } from "../src/desk/Specifications";
import { answers } from "./page";

const source = {
  source: "Catalog", subject: "catalog_example", claim: "Example", value: "Example motor", has_crop: false,
  text: ["https://baspartsales.com/products/example", "Listed P/N\tABC123", "Voltage\t24V"], confidence: null,
};
const capture = {
  ...answers.part_confirmed.part!, confirmed: null, raw: { part: null, serial: null, description: null },
};

test("a similar item cannot fill unread identifiers", () => {
  const page = render(<Specifications standalone part={{ ...capture, agent_findings: [source] }} />);
  expect(page.container.querySelector("details")?.open).toBe(false);
  expect(screen.getAllByText("Unread")).toHaveLength(2);
  expect(screen.getByText(/Example only/)).toBeDefined();
  expect((screen.getByLabelText("Catalog part number") as HTMLInputElement).value).toBe("");
});

test("source details open first and keep catalog fields separate from serial and part numbers", () => {
  const original = { ...source, subject: "photo_source", value: "Published motor" };
  const page = render(<Specifications standalone part={{ ...capture, agent_findings: [source, original] }} />);
  expect(page.container.querySelector("details")?.open).toBe(true);
  expect(screen.getByText("24V")).toBeDefined();
  expect(screen.queryByText("Example motor")).toBeNull();
  expect(screen.getAllByText("Unread")).toHaveLength(2);
});

test("a matching document number pre-fills the catalog query", () => {
  render(<CatalogLookup initial="SAMPLE123" />);
  expect((screen.getByLabelText("Catalog part number") as HTMLInputElement).value).toBe("SAMPLE123");
});

test("the review shows available estimates and warns when only one object was checked", () => {
  const size = { ...source, subject: "size", value: "30 mm", claim: "About 30 mm wide.", text: [] };
  const warning = { ...size, subject: "other_parts", value: "1", claim: "Only the largest one was checked." };
  render(<Specifications standalone part={{ ...capture, agent_findings: [warning, size] }} />);
  expect(screen.getByText(size.claim)).toBeDefined();
  expect(screen.getByText(warning.claim).closest("details")).toBeNull();
});
