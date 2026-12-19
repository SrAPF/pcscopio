"use strict";

/** Outdated: what no longer gets security fixes, the sure ones first, each with since when, why and what to do. */
function outdatedView() {
  const headline = make("h1"), summary = make("p", "note"), rows = make("ul", "sentences outdated");
  const notes = make("div");
  page.append(headline, summary, make("p", "note", t("outdated.intro")), rows, notes);

  const draw = whenChanged(data => {
    headline.textContent = data.headline;
    summary.textContent = data.summary;
    rows.replaceChildren(...data.rows.map(r => make("li", "l-" + r.level, null,
      make("h2", "", r.title), make("p", "", r.detail), make("p", "tip", r.tip),
      ...r.links.filter(v => VIEWS[v]).map(v => button("plain", t("outdated.go." + v), () => open(v))))));
    rows.hidden = !data.rows.length;
    notes.replaceChildren(...data.notes.map(n => make("p", "note", n)));
  });
  return data => { draw(data); return 600000; };
}
