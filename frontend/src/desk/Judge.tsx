import type { Judgement, Point } from "../backends/types";

const COMPARED = new Set(["part_number", "serial_number"]);

/** A value with the characters marked that differ from the other value. */
function Marked({ value, other }: { value: string; other: string }) {
  const plan = Array.from(value, (letter, place) => (letter === other[place] ? "=" : "x")).join("");
  return Array.from(plan.matchAll(/=+|x+/g), ({ 0: run, index }) => {
    const text = value.slice(index, index + run.length);
    return run.startsWith("x") ? <mark key={index}>{text}</mark> : text;
  });
}

/** One thing for the inspector to settle, and what each side says. */
function PointEntry({ point: { subject, statement, sides } }: { point: Point }) {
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
