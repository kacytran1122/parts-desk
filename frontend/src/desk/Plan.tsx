import type { Plan, Task } from "../backends/types";
import { SourceLink } from "./Source";

const WHEN: Record<Task["status"], string> = { done: "Done", next: "Next", open: "Later" };

/** Every step of the inspection, one press away: what is done, what comes next, and what is left. */
export function WholePlan({ plan: { goal, tasks } }: { plan: Plan }) {
  const done = tasks.filter(({ status }) => status === "done").length;
  return (
    <details className="fold plan" id="plan">
      <summary>{`Plan: ${done} of ${tasks.length} steps done`}</summary>
      <p>{goal}</p>
      <ol>
        {tasks.map(({ name, title, reason, who, status, reference }) => (
          <li key={name} data-status={status}>
            <b><span className="unseen">{`${WHEN[status]}: `}</span>{title}</b> <span className="sub">{who}</span>
            <p>{reason}{reference && <> <SourceLink reference={reference} /></>}</p>
          </li>
        ))}
      </ol>
    </details>
  );
}
