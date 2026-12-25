import type { Kind } from "../backends/types";
import { Action, Icon } from "./controls";
import { SCENES, TRAINING_PHOTOS } from "./scenes";
import { useSheet } from "./sheet";

const PAPER = "M6 3h9l4 4v14H6zM15 3v4h4M9.5 12h6M9.5 16h6";

/** The training photos for whoever has nothing to scan. With several to choose from, the button opens a list. */
export function Samples({ kind }: { kind: Kind }) {
  const sheet = useSheet();
  const { samples: [first, ...more] } = SCENES[kind];
  const face = <><Icon lines={PAPER} />Training photo</>;
  if (!first || !more.length) return <Action id="sample" quiet onPress={() => first && sheet.takeSample("sample", kind, first)}>{face}</Action>;
  return (
    <>
      <Action id="sample" quiet opens="samples">{face}</Action>
      <div id="samples" className="samples" popover="auto">
        <div className="bar">
          <h3>Pick a training photo</h3>
          <button type="button" className="cta-quiet" popoverTarget="samples" popoverTargetAction="hide">Close</button>
        </div>
        <ul>
          {[first, ...more].map((sample) => (
            <li key={sample.name}>
              <button type="button" popoverTarget="samples" popoverTargetAction="hide" onClick={() => sheet.takeSample("sample", kind, sample)}>
                <img src={`${TRAINING_PHOTOS}/${sample.file}`} alt="" width="1200" height="780" loading="lazy" />{sample.title}
              </button>
            </li>
          ))}
        </ul>
      </div>
    </>
  );
}
