import { useRef, useState } from "react";
import { Picture } from "./Picture";
import { nameOf } from "./words";
import type { Capture } from "../backends/types";

type Entry = { title: string; url: string; fields: Record<string, string> };
type Index = Record<string, Entry[]>;
const source = /^https:\/\/(?:n2t\.net\/ark:\/65665\/|(?:baspartsales\.com|safeskiesparts\.com|www\.globalparts\.com)\/products\/)/;

function Details({ entry }: { entry: Entry }) {
  if (!source.test(entry.url)) return null;
  const fields = Object.entries(entry.fields);
  return (
    <div className="catalog-spec">
      <a href={entry.url} target="_blank" rel="noreferrer">{entry.title} ↗</a>
      {fields.length ? <dl>{fields.map(([key, value]) => (
        <div key={key}><dt>{key}</dt><dd>{value}</dd></div>
      ))}</dl> : <p className="sub">No specifications published in this record.</p>}
    </div>
  );
}

export function Specifications({ part, standalone }: { part: Capture; standalone: boolean }) {
  const findings = part.agent_findings ?? [];
  const original = findings.find((f) => f.subject === "photo_source");
  const example = original ?? findings.find((f) => f.subject === "catalog_example");
  const advice = findings.find((f) => f.subject === "visual_review");
  const [url, ...lines] = example?.text ?? [];
  const fields = Object.fromEntries(lines.map((line) => line.split("\t")));
  const evidence = findings.filter((f) =>
    ["part_tag", "size", "data_plate", "unread_codes"].includes(f.subject) && (f.value || f.has_crop || f.text.length));
  const others = findings.find((f) => f.subject === "other_parts");
  const values = part.confirmed ?? part.raw;
  return (
    <>
      {standalone && <dl className="identity">
        <div><dt>Part number</dt><dd>{values.part || "Unread"}</dd></div>
        <div><dt>Serial number</dt><dd>{values.serial || "Unread"}</dd></div>
      </dl>}
      {standalone && values.description && <p>{values.description}</p>}
      {advice && (!advice.value || advice.claim.includes("disagree")) &&
        <p className="sub">{advice.value ? "Catalog differs. Check the nameplate." : "Try a closer side view."}</p>}
      {others && <p className="attention">{others.claim}</p>}
      {evidence.length > 0 && (
        <details className="fold">
          <summary>Photo evidence</summary>
          {evidence.map((f) => (
            <section className="scan-proof" key={f.subject}>
              <strong>{nameOf(f.subject)}</strong>
              <p>{f.claim}</p>
              {f.text.map((line, i) => <p key={i}>{line}</p>)}
              {f.has_crop && <Picture captureId={part.id} subject={f.subject} title={nameOf(f.subject)} description={f.claim} />}
            </section>
          ))}
        </details>
      )}
      {url && example?.value && source.test(url) && (
        <details className="fold" open={!!original}>
          <summary>{original ? "Source photo · catalog specs" : "Similar part · catalog specs"}</summary>
          {!original && <p className="sub">Example only. These specifications belong to another part.</p>}
          <Details entry={{ url, title: example.value, fields }} />
        </details>
      )}
      {standalone && <CatalogLookup initial={values.part ?? ""} />}
    </>
  );
}

export function CatalogLookup({ initial = "" }: { initial?: string }) {
  const [number, setNumber] = useState(initial);
  const index = useRef<Index | null>(null);
  const [results, setResults] = useState<Entry[] | null>(null);
  const [status, setStatus] = useState("");
  const current = useRef(0);

  async function search() {
    const request = ++current.current;
    const key = number.trim().toUpperCase();
    setStatus("Searching…");
    try {
      if (!index.current) {
        const response = await fetch("/static/parts.json");
        if (!response.ok) throw new Error();
        index.current = await response.json() as Index;
      }
      if (request !== current.current) return;
      setResults(Object.hasOwn(index.current, key) ? index.current[key] ?? [] : []);
      setStatus("");
    } catch {
      if (request === current.current) setStatus("Catalog unavailable. Try again.");
    }
  }

  return (
      <details className="fold">
        <summary>{initial ? "Catalog lookup · " + initial : "Look up a part number"}</summary>
        <form className="lookup" onSubmit={(event) => { event.preventDefault(); void search(); }}>
          <input aria-label="Catalog part number" maxLength={32} placeholder="Exact P/N" value={number}
            onChange={(event) => { current.current++; setNumber(event.target.value); setResults(null); setStatus(""); }} />
          <button type="submit" className="cta cta-quiet" disabled={!number.trim() || status === "Searching…"}>Find</button>
        </form>
        <p role="status" className="sub">{status || (results
          ? results.length ? "Catalog only. Verify applicability." : "No exact listing found."
          : "")}</p>
        {results?.map((entry) => <Details key={entry.url} entry={entry} />)}
      </details>
  );
}
