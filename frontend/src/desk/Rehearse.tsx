import { TRAINING_PHOTOS } from "./scenes";
import { useSheetState } from "./sheet";

const WITH_A_PART = {
  title: "No part at hand?",
  advice: "Any small metal ring, nut or tube will do. Place the printed tag beside it.",
};
const ONLY_PAPERS = {
  title: "No paper at hand?",
  advice: "Print these samples or scan them on another screen.",
};

function PrintOut({ name, children }: { name: string; children: string }) {
  return <a href={`${TRAINING_PHOTOS}/${name}.png`} target="_blank" rel="noopener">{children}</a>;
}

/** What to put in front of the camera, for whoever has nothing at hand. */
export function Rehearse() {
  const { noPartPhotos } = useSheetState();
  const { title, advice } = noPartPhotos ? ONLY_PAPERS : WITH_A_PART;
  return (
    <section className="rehearse" aria-labelledby="rehearse-title">
      <div>
        <h2 id="rehearse-title">{title}</h2>
        <p>{advice}</p>
        <p className="links">
          <PrintOut name="tag">Practice tag</PrintOut>
          <PrintOut name="missing">Certificate, section missing</PrintOut>
          <PrintOut name="clean">Certificate, section present</PrintOut>
        </p>
      </div>
      <div className="papers" aria-hidden="true">
        <img src={`${TRAINING_PHOTOS}/missing.png`} alt="" width="1200" height="780" />
        {noPartPhotos ? <img src={`${TRAINING_PHOTOS}/tag.png`} alt="" width="1050" height="610" />
          : <img src="/static/img/part.webp" alt="" width="1280" height="853" />}
      </div>
    </section>
  );
}
