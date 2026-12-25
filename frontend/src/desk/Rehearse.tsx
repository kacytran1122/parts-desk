import { TRAINING_PHOTOS } from "./scenes";

function PrintOut({ name, children }: { name: string; children: string }) {
  return <a href={`${TRAINING_PHOTOS}/${name}.png`} target="_blank" rel="noopener">{children}</a>;
}

/** Papers for the camera, for whoever has none at hand. */
export function Rehearse() {
  return (
    <section className="rehearse" aria-labelledby="rehearse-title">
      <div>
        <h2 id="rehearse-title">No paper at hand?</h2>
        <p>Print the practice tag and a certificate, or open them on a second screen. Then hold them in front of the camera.</p>
        <p className="links">
          <PrintOut name="tag">Practice tag</PrintOut>
          <PrintOut name="missing">Certificate, section missing</PrintOut>
          <PrintOut name="clean">Certificate, section present</PrintOut>
        </p>
      </div>
      <div className="papers" aria-hidden="true">
        <img src={`${TRAINING_PHOTOS}/missing.png`} alt="" width="1200" height="780" />
        <img src={`${TRAINING_PHOTOS}/tag.png`} alt="" width="1050" height="610" />
      </div>
    </section>
  );
}
