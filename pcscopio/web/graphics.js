"use strict";

/** Graphics: one card for each graphics card, the programs using it now, and what was chosen for some programs. */
function graphicsView() {
  const headline = make("h1"), cards = make("div", "health"), choices = make("section", "graphics-choices");
  const notes = make("div", "health-notes");
  page.append(headline, make("p", "note", t("graphics.intro")), cards, choices, notes);

  const draw = whenChanged(data => {
    headline.textContent = data.headline;
    cards.replaceChildren(...data.cards.map(c => make("section",
      "card health-card " + (c.role === "dedicated" ? "l-warning" : "l-ok"), null,
      make("div", "", null, make("h2", "", c.name), make("p", "category", c.kind)),
      make("p", "", c.what),
      c.state && make("h3", "health-title", c.state),
      c.programs && c.programs.length && make("div", "", null, make("h3", "health-title", t("graphics.programs_title")),
        make("ul", "graphics-programs", null, ...c.programs.map(p => make("li", "", null,
          make("span", "", p.name), make("span", "category", p.text))))),
      c.facts.length && make("dl", "health-facts", null,
        ...c.facts.map(([label, value]) => make("div", "", null, make("dt", "", label), make("dd", "", value)))))));
    choices.hidden = !data.choices.length;
    choices.replaceChildren(make("h2", "", data.choices_title), make("p", "note", t("graphics.choices_intro")),
      make("ul", "graphics-programs", null, ...data.choices.map(c => make("li", "", null,
        make("span", "", c.program), make("span", "category", c.choice)))));
    notes.replaceChildren(...data.notes.map(n => make("p", "note", n)));
  });
  return data => { draw(data); return 10000; };
}
