// Replays inspections through the public site's rules. Reads JSON from stdin, prints the view after each step.
import { readFileSync } from "node:fs";

const cases = await import(process.argv[2]);
const captureId = (item, step) => (step.stale ? "not-the-active-one" : item.active);

const actions = {
  capture: (item, { kind, source, answer, photo: { original, ...photo } }) =>
    cases.record(item, { ...(answer ? cases.readingFrom(answer) : photo), kind, source }),
  unreadable: (item, step) => cases.recordUnreadable(item, step.kind, step.source, step.message),
  confirm: (item, step) => cases.confirm(item, captureId(item, step), step.corrections),
  retake: (item, step) => cases.retake(item, captureId(item, step)),
  close: (item) => cases.close(item),
};

function replay(steps) {
  let item = cases.openCase();
  const views = [cases.view(item)];
  for (const step of steps) {
    try {
      item = actions[step.do](item, step);
      views.push(cases.view(item));
    } catch (error) {
      views.push({ error: error.message });
    }
  }
  return views;
}

const scenarios = JSON.parse(readFileSync(0, "utf8"));
process.stdout.write(JSON.stringify(Object.fromEntries(Object.entries(scenarios).map(([name, steps]) => [name, replay(steps)]))));
