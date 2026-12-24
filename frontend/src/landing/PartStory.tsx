/**
 * What the app found in the training photo of the part, drawn in the photo's own pixels.
 * tests/test_pages.py compares the lines and the sizes with the scene that the photo was drawn from.
 */
function Found() {
  return (
    <svg className="found" viewBox="0 150 1440 960" aria-hidden="true">
      <defs>
        <marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
          <path d="M0 1 9 5 0 9z" />
        </marker>
      </defs>
      <g className="shape">
        <ellipse cx="441" cy="593" rx="116" ry="169" transform="rotate(77.4 441 593)" pathLength="1" />
        <ellipse cx="393" cy="408" rx="116" ry="191" transform="rotate(79.7 393 408)" pathLength="1" />
        <path pathLength="1" d="M1055 419 1268 423 1311 575 1075 570z" />
      </g>
      <path className="outline" d="M754 378 1301 391 1372 618 735 610zM802 762 832 752 1232 715 1312 904 838 965z" />
      <path className="limits" d="M279 646 315 805M609 572 645 731M195 446 88 486M266 634 159 674" />
      <path className="size" d="M312 791 642 717" />
      <path className="size" d="M102 481 173 669" />
      <g className="label">
        <rect x="393" y="720" width="168" height="68" rx="34" /><text x="477" y="770">49 mm</text>
        <rect x="53" y="541" width="168" height="68" rx="34" /><text x="137" y="591">35 mm</text>
      </g>
      <g className="number">
        <circle cx="245" cy="351" r="34" /><text x="245" y="367">1</text>
        <circle cx="754" cy="378" r="34" /><text x="754" y="394">2</text>
        <circle cx="815" cy="757" r="34" /><text x="815" y="773">3</text>
      </g>
    </svg>
  );
}

export function PartStory() {
  return (
    <section className="wrap section part-story" id="the-part">
      <div className="part-intro">
        <h2>It looks at the part, too</h2>
        <p>
          Lay the tag beside it and take one more photo. This needs{" "}
          <a href="https://github.com/kacytran1122/parts-desk#with-a-photo-of-the-part">your own server</a>. The public demo checks only
          the papers.
        </p>
      </div>
      <div className="picture-frame">
        <div className="frame-bar" aria-hidden="true"><span /><span /><span /></div>
        <div className="sheet">
          <img src="/static/img/part.webp" width="1280" height="853" loading="lazy"
            alt="A steel bushing on a gray table, with its training tag and a metal data plate beside it. The app has outlined all three." />
          <Found />
        </div>
      </div>
      <div className="part-notes">
        <ol className="legend">
          <li><h3>Rough size</h3><p>49 by 35 mm. Really 48 by 36.</p></li>
          <li><h3>The tag</h3><p>Is it the one you confirmed?</p></li>
          <li><h3>The data plate</h3><p>Up close, for you to read.</p></li>
        </ol>
        <p className="limit">It can't tell which part it sees. That's your job.</p>
      </div>
    </section>
  );
}
