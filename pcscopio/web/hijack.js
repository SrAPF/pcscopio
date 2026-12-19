"use strict";

/** Has my network or browser been changed? One block per place, each finding with how to undo it. */
function hijackView() {
  const headline = make("h1"), groups = make("div", "hijack"), note = make("p", "note");
  page.append(headline, groups, note);

  const draw = whenChanged(data => {
    headline.textContent = data.headline;
    note.textContent = data.note;
    groups.replaceChildren(...data.groups.map(g => make("section", "hijack-group", null,
      make("h2", "", g.title), g.intro && make("p", "note", g.intro),
      make("ul", "sentences", null, ...g.findings.map(f => make("li", "l-" + f.level, null,
        make("h3", "", f.title),
        f.detail && make("p", "hijack-detail", f.detail),
        f.how && make("details", "", null, make("summary", "", t("hijack.how_title")), make("p", "", f.how)),
        f.link && button("plain", t("ui.tab." + f.link), () => open(f.link))))))));
  });
  return data => { draw(data); return 60000; };
}
