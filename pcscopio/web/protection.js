"use strict";

/** Are you protected? One row per defence, the most serious first, each with what to do. */
function protectionView() {
  const headline = make("h1"), summary = make("p", "protection-summary"), rows = make("ul", "sentences protection");
  const notes = make("div");
  page.append(headline, summary, make("p", "note", t("protection.intro")), rows, notes);

  const draw = whenChanged(data => {
    headline.textContent = data.headline;
    summary.textContent = data.summary;
    summary.className = "protection-summary l-" + data.level;
    rows.replaceChildren(...data.rows.map(r => make("li", "l-" + r.level, null,
      make("h2", "", r.title), make("p", "", r.detail), r.tip && make("p", "tip", r.tip),
      r.link && VIEWS[r.link] && button("plain", t("protection.go." + r.link), () => open(r.link)))));
    notes.replaceChildren(...data.notes.map(n => make("p", "note", n)));
  });
  return data => { draw(data); return 120000; };
}
