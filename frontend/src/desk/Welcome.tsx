const FIXTURES = "/static/fixtures";

function PrintOut({ name, children }: { name: string; children: string }) {
  return <a href={`${FIXTURES}/${name}.png`} target="_blank" rel="noopener">{children}</a>;
}

/** What the page shows before the first inspection. */
export function Welcome() {
  return (
    <section id="empty" className="empty" aria-label="How an inspection works">
      <ol>
        <li><b>Read the tag</b><span>Use the training tag, or a photo of its QR code.</span></li>
        <li><b>Add the certificate</b><span>Pick one of five training photos, or upload your own printout.</span></li>
        <li><b>Review three findings</b><span>Open the evidence behind each one, then export the report.</span></li>
      </ol>
      <div className="rehearse">
        <div>
          <h2>Rehearse with real paper</h2>
          <p>Print the practice tag and a certificate, then photograph them with your phone. Keep all four corner marks in the photo.</p>
          <p className="links">
            <PrintOut name="tag">Practice tag</PrintOut>
            <PrintOut name="missing">Certificate, section missing</PrintOut>
            <PrintOut name="clean">Certificate, section present</PrintOut>
          </p>
        </div>
        <div className="papers" aria-hidden="true">
          <img src={`${FIXTURES}/missing.png`} alt="" width="1200" height="780" />
          <img src={`${FIXTURES}/tag.png`} alt="" width="1050" height="610" />
        </div>
      </div>
    </section>
  );
}
