"use strict";

/** Screens: a card for each monitor, with what could be better and where to change it. */
function screensView() {
  const headline = make("h1"), cards = make("div", "health screens"), notes = make("div");
  page.append(headline, make("p", "note", t("screens.intro")), cards, notes);

  const draw = whenChanged(data => {
    headline.textContent = data.headline;
    cards.replaceChildren(...data.monitors.map(screensCard));
    notes.replaceChildren(...data.notes.map(n => make("p", "note", n)));
  });
  return data => { draw(data); return 10000; };
}

function screensCard(m) {
  return make("section", "card l-" + m.level, null,
    make("div", "", null, make("h2", "", m.name), m.primary && make("p", "category", t("screens.primary"))),
    make("ul", "sentences", null, ...m.findings.map(f => make("li", "l-" + f.level, null,
      make("h3", "", f.title), make("p", "", f.detail), f.where && make("p", "tip", f.where)))),
    m.facts.length > 0 && make("dl", "health-facts", null,
      ...m.facts.map(([label, value]) => make("div", "", null, make("dt", "", label), make("dd", "", value)))));
}
