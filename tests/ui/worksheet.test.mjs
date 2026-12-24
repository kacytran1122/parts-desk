// Runs the real worksheet script against a small stand-in for the page and the server.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import test from "node:test";
import vm from "node:vm";

const script = readFileSync(join(import.meta.dirname, "../../src/partsdesk/static/app.js"), "utf8");
const settled = () => new Promise((resolve) => setTimeout(resolve, 0));

function element() {
  const listeners = {};
  return {
    value: "", textContent: "", hidden: false, files: [], toggleAttribute() {}, replaceChildren() {},
    addEventListener: (name, listener) => { listeners[name] = listener; },
    click: () => listeners.click?.(),
  };
}

/** Open the worksheet on a server that gives every photo its own reading. */
async function openWorksheet() {
  const nodes = new Map();
  const el = (id) => nodes.get(id) ?? nodes.set(id, element()).get(id);
  const confirmed = [];
  let photos = 0;
  let pending = null;
  const answer = (path, body) => {
    if (path.endsWith("/fixtures")) pending = { id: `photo${photos += 1}`, kind: "tag", source: "training_fixture", reason: "Read.", raw: { part: "1856M94P01", serial: "00482" } };
    if (path.endsWith("/confirm")) confirmed.push(body);
    if (/\/(confirm|retake)$/.test(path)) pending = null;
    return { id: "case", stage: "awaiting_tag", review_status: "human_review", tag: null, certificate: null, pending, latest_certificate_attempt: null, issuer_draft: null, rule: { id: "R", version: "1", scope: "", source_url: "" }, events: [], last_seq: photos, findings: [] };
  };
  const fetch = async (path, { body } = {}) => ({ ok: true, json: async () => answer(path, body && JSON.parse(body)) });
  const sessionStorage = { getItem: () => null, setItem() {} };
  const document = { getElementById: el, createElement: element, addEventListener() {}, visibilityState: "visible" };
  vm.runInNewContext(script, { document, fetch, sessionStorage, FormData, URL, setTimeout, encodeURIComponent });
  await settled();
  const press = async (id) => { el(id).click(); await settled(); };
  await press("new");
  return { el, press, confirmed };
}

test("a correction typed for one reading never reaches another reading", async () => {
  const { el, press, confirmed } = await openWorksheet();
  await press("tag");
  el("fix-serial").value = "99999";
  await press("retake");
  await press("tag");
  await press("confirm");
  assert.deepEqual(confirmed, [{}]);
});

test("a correction is sent for its own reading", async () => {
  const { el, press, confirmed } = await openWorksheet();
  await press("tag");
  el("fix-serial").value = "00777";
  await press("confirm");
  assert.deepEqual(confirmed, [{ serial: "00777" }]);
  assert.equal(el("fix-serial").value, "");
});
