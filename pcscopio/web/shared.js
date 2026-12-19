"use strict";

/** Shared folders: how sharing is switched on, then one card per shared folder or printer. */
function sharedView() {
  const headline = make("h1"), rows = make("ul", "sentences shared-rows"), cards = make("div", "shared-grid");
  const notes = make("div", "shared-notes");
  page.append(headline, make("p", "note", t("shared.intro")), rows, cards, notes);

  const draw = whenChanged(data => {
    headline.textContent = data.headline;
    rows.replaceChildren(...data.rows.map(r => make("li", "l-" + r.level, null,
      make("h2", "", r.title), make("p", "", r.detail), r.tip && make("p", "tip", r.tip))));
    cards.replaceChildren(...data.cards.map(sharedCard));
    notes.replaceChildren(...data.notes.map(n => make("p", "note", n)));
  });
  return data => { draw(data); return 30000; };
}

function sharedCard(c) {
  const facts = make("dl", "health-facts", null,
    ...c.facts.map(([label, value]) => make("div", "", null, make("dt", "", label), make("dd", "", value))));
  return make("section", "card shared-card l-" + c.level, null,
    make("div", "", null, make("h2", "", c.name), make("p", "category", c.type)),
    make("h3", "health-title", c.title),
    make("p", "", c.detail),
    facts,
    make("p", "note", c.tip));
}
