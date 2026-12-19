"use strict";

/** The event log explained: one card for each kind of problem, the gravest first, and what doesn't matter folded. */
function eventsView() {
  const headline = make("h1"), intro = make("p", "note"), cards = make("div", "events-cards");
  const calm = make("details", "events-more"), unknown = make("details", "events-more"), notes = make("div");
  page.append(headline, intro, cards, calm, unknown, notes);

  const card = c => make("section", "card events-card l-" + c.level, null,
    make("h2", "events-title", c.title),
    make("p", "category", c.count_text),
    make("p", "", c.detail),
    c.kinds.length > 1 && make("div", "", null, make("h3", "", t("events.what")),
      make("ul", "events-list", null, ...c.kinds.map(k => make("li", "", k)))),
    c.subjects.length && make("div", "", null, make("h3", "", t("events.which")),
      make("ul", "events-list", null, ...c.subjects.map(s => make("li", "", null, make("span", "", s.name),
        s.count > 1 && make("span", "value", "×" + s.count))))),
    make("div", "", null, make("h3", "", t("events.todo")), make("p", "", c.todo)),
    c.link && button("plain", t("ui.tab." + c.link), () => open(c.link)));

  const draw = whenChanged(data => {
    headline.textContent = data.headline;
    intro.textContent = data.intro;
    cards.replaceChildren(...data.cards.map(card));
    calm.hidden = !data.calm.length;
    calm.replaceChildren(make("summary", "", t("events.calm")), make("div", "events-cards", null, ...data.calm.map(card)));
    unknown.hidden = !data.unknown.count;
    unknown.replaceChildren(make("summary", "", data.unknown.text),
      make("h3", "", t("events.sources")),
      make("ul", "events-list", null, ...data.unknown.sources.map(s => make("li", "", null,
        make("span", "", s.name), make("span", "value", "×" + s.count)))));
    notes.replaceChildren(...data.notes.map(n => make("p", "note", n)));
  });
  return data => { draw(data); return 300000; };
}
