import type { Judgement, Point } from "../backends/types";
import { Action } from "./controls";
import { useSheet, useSheetState } from "./sheet";
import { Source } from "./Source";
import { clock, label } from "./words";

const COMPARED = new Set(["part_number", "serial_number"]);

/** A value with the characters marked that differ from the other value. */
function Marked({ value, other }: { value: string; other: string }) {
  const plan = Array.from(value, (letter, place) => (letter === other[place] ? "=" : "x")).join("");
  return Array.from(plan.matchAll(/=+|x+/g), ({ 0: run, index }) => {
    const text = value.slice(index, index + run.length);
    return run.startsWith("x") ? <mark key={index}>{text}</mark> : text;
  });
}

/** The inspections in which the same part was on the desk before. */
function EarlierCases() {
  const sheet = useSheet();
  const cases = useSheetState().inspection?.seen_before ?? [];
  return cases.map(({ id, opened_at: opened, review_status: status }) => (
    <div key={id} className="earlier-case">
      <p><b><time dateTime={new Date(opened * 1000).toISOString()}>{clock(opened)}</time></b> <span>{label(status)}</span></p>
      <Action id={`case-${id}`} quiet onPress={() => sheet.showCase(id)}>Open <span className="unseen">{`case ${id}`}</span></Action>
    </div>
  ));
}

/** One thing for the inspector to settle, and what each side says. */
function PointEntry({ point: { subject, statement, sides, reference } }: { point: Point }) {
  const [first, second] = sides;
  const isComparable = COMPARED.has(subject) && sides.length === 2 && first?.value.length === second?.value.length;
  return (
    <li>
      <p>{statement}</p>
      {sides.length > 0 && (
        <dl className="sides">
          {sides.map(({ who, value }, place) => (
            <div key={who}>
              <dt>{who}</dt>
              <dd>{isComparable ? <Marked value={value} other={sides[1 - place]!.value} /> : value}</dd>
            </div>
          ))}
        </dl>
      )}
      {subject === "seen_before" && <EarlierCases />}
      {reference && <Source reference={reference} />}
    </li>
  );
}

function Points({ id, title, points }: { id: string; title: string; points: Point[] }) {
  if (!points.length) return null;
  return (
    <div className={id}>
      <h3>{title}</h3>
      <ul id={id}>{points.map((point) => <PointEntry key={point.statement} point={point} />)}</ul>
    </div>
  );
}

export function Judge({ judge }: { judge: Judgement }) {
  return (
    <section className="panel judge" id="judge" aria-labelledby="judge-title">
      <h2 id="judge-title" tabIndex={-1}>Before you decide</h2>
      <p>{judge.summary}</p>
      <div className="points">
        <Points id="disagreements" title="Does not fit" points={judge.disagreements} />
        <Points id="questions" title="Still open" points={judge.open_questions} />
      </div>
    </section>
  );
}
