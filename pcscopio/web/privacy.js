"use strict";

/** Which programs used the camera, the microphone and the location, and when. One block for each. */
function privacyView() {
  const headline = make("h1"), summary = make("p", "note"), blocks = make("div", "privacy"), notes = make("div");
  page.append(headline, summary, blocks, notes);

  const draw = whenChanged(data => {
    headline.textContent = data.headline;
    summary.textContent = data.summary;
    summary.hidden = !data.summary;
    blocks.replaceChildren(...data.sections.map(s => make("section", "privacy-block", null,
      make("h2", "", s.title),
      ...s.switches.map(w => make("p", w.level === "ok" ? "note" : "alert", w.text)),
      s.apps.length ? privacyList(s.apps.slice(0, SHOWN)) : make("p", "dim", s.empty),
      s.apps.length > SHOWN && make("details", "", null,
        make("summary", "", t("privacy.others", { n: s.apps.length - SHOWN })), privacyList(s.apps.slice(SHOWN))),
      s.how && make("p", "note", s.how))));
    notes.replaceChildren(...data.notes.map(n => make("p", "note", n)));
  });
  return data => { draw(data); return 10000; };
}

const SHOWN = 8; // the rest waits behind a click, so that the three blocks stay short

function privacyList(apps) {
  return make("ul", "list", null, ...apps.map(a => make("li", a.now ? "privacy-now" : "", null,
    make("div", "", null, make("span", "name", a.name), make("span", "value", a.when),
      ...a.details.map(d => make("small", "", d))))));
}
