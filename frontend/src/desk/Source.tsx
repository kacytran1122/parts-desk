import type { Reference } from "../backends/types";

/** A link to the official text. The addresses are written down in library.py. None of them comes from a photo. */
export function SourceLink({ reference: { source, url } }: { reference: Reference }) {
  return <a href={url} target="_blank" rel="noopener noreferrer">{source}</a>;
}

/** Why something matters, in our own words, and the official text that says so. */
export function Source({ reference }: { reference: Reference }) {
  return (
    <details className="source">
      <summary>{reference.title}</summary>
      <p>{reference.text} <SourceLink reference={reference} /></p>
    </details>
  );
}
