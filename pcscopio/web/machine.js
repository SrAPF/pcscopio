"use strict";

/** About this computer: a short spec sheet, what an upgrade would change most, and Windows 11. */
function machineView() {
  const headline = make("h1"), subtitle = make("p", "machine-subtitle"), sheet = make("dl", "machine-sheet");
  const support = make("ul", "sentences"), upgrades = make("ul", "sentences"), w11 = make("section", "machine-w11");
  const notes = make("div");
  page.append(headline, subtitle, make("p", "note", t("machine.intro")),
    make("div", "machine-grid", null,
      make("section", "", null, make("h2", "", t("machine.sheet")), sheet),
      make("section", "", null, support, make("h2", "", t("machine.upgrades")), upgrades, w11)),
    notes);

  const sentence = s => make("li", "l-" + s.level, null, make("h3", "", s.title), make("p", "", s.detail),
    s.link && button("plain", t("ui.tab." + s.link), () => open(s.link)));

  const draw = whenChanged(data => {
    headline.textContent = data.headline;
    subtitle.textContent = [data.subtitle, data.verdict_detail].filter(Boolean).join(". ");
    sheet.replaceChildren(...data.sheet.map(row => make("div", "", null,
      make("dt", "", row.label), make("dd", "", null, make("strong", "", row.value), make("p", "", row.detail)))));
    support.replaceChildren(sentence(data.support));
    upgrades.replaceChildren(...data.upgrades.map(sentence));
    const w = data.windows11;
    w11.hidden = !w;
    if (w) {
      w11.replaceChildren(make("h2", "", t("machine.w11.title")),
        make("ul", "sentences", null, sentence(w)),
        w.checks.length && make("ul", "machine-checks", null, ...w.checks.map(c => make("li", "s-" + c.state, null,
          make("span", "machine-state", t("machine.w11.state." + c.state)),
          make("div", "", null, make("strong", "", c.label), make("p", "", c.detail))))));
    }
    notes.replaceChildren(...data.notes.map(n => make("p", "note", n)));
  });
  return data => { draw(data); return 300000; };
}
