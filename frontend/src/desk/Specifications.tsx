import { useRef, useState } from "react";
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

export function Specifications({ part }: { part: Capture }) {
  const findings = part.agent_findings ?? [];
  const original = findings.find((f) => f.subject === "photo_source");
  const example = original ?? findings.find((f) => f.subject === "catalog_example");
  const advice = findings.find((f) => f.subject === "visual_review");
  const [url, ...lines] = example?.text ?? [];
  const fields = Object.fromEntries(lines.map((line) => line.split("\t")));
  const [number, setNumber] = useState("");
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
    <>
      {advice && <p className="sub">{!advice.value ? "Try a closer side view." : advice.claim.includes("disagree") ? "Catalog differs. Check the nameplate." : "Check the nameplate or add a tag."}</p>}
      {url && example?.value && source.test(url) && (
        <details className="fold">
          <summary>{original ? "Source photo · catalog specs" : "Similar part · catalog specs"}</summary>
          <p className="sub">{original ? "Specifications for this published photo." :
            "Example only. Verify your part separately."}</p>
          <Details entry={{ url, title: example.value, fields }} />
        </details>
      )}
      <details className="fold">
        <summary>Look up a part number</summary>
        <form className="lookup" onSubmit={(event) => { event.preventDefault(); void search(); }}>
          <input aria-label="Catalog part number" maxLength={32} placeholder="Exact P/N" value={number}
            onChange={(event) => { current.current++; setNumber(event.target.value); setResults(null); setStatus(""); }} />
          <button type="submit" className="cta cta-quiet" disabled={!number.trim() || status === "Searching…"}>Find</button>
        </form>
        <p role="status" className="sub">{status || (results
          ? results.length ? "Listed specifications only. Verify against the manufacturer’s records." : "No exact listing found."
          : "Search supplier listings without changing the inspection.")}</p>
        {results?.map((entry) => <Details key={entry.url} entry={entry} />)}
      </details>
    </>
  );
}
