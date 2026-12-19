"use strict";

/** Why won't it print? What is wrong first, then a card for each printer with what waits in its queue. */
function printerView() {
  const headline = make("h1"), checks = make("ul", "sentences"), cards = make("div", "health printer-cards");
  const virtual = make("section", "printer-part"), steps = make("details", "printer-part"), notes = make("div");
  page.append(headline, make("p", "note", t("printer.intro")), checks, cards, virtual, steps, notes);

  const draw = whenChanged(data => {
    headline.textContent = data.headline;
    checks.replaceChildren(...data.checks.map(c => make("li", "l-" + c.level, null,
      make("h2", "", c.title), make("p", "", c.detail))));
    cards.replaceChildren(...data.printers.filter(p => !p.virtual || p.default).map(printerCard));
    const others = data.printers.filter(p => p.virtual && !p.default);
    virtual.hidden = !others.length;
    virtual.replaceChildren(make("h2", "", t("printer.virtual_title")), make("ul", "list", null,
      ...others.map(p => make("li", "", null, make("div", "", null, make("span", "name", p.name))))));
    steps.replaceChildren(make("summary", "", t("printer.still")),
      make("ul", "", null, ...data.steps.map(s => make("li", "", s))));
    notes.replaceChildren(...data.notes.map(n => make("p", "note", n)));
  });
  return data => { draw(data); return 10000; };
}

function printerCard(p) {
  return make("section", "card l-" + p.level, null,
    make("div", "", null, make("h2", "", p.name), make("p", "category", null,
      p.default ? make("span", "printer-default", t("printer.default")) : null, p.kind_text)),
    make("h3", "health-title", p.state_text),
    p.level !== "ok" && make("p", "", p.detail),
    p.jobs.length > 0 && make("div", "", null, make("h3", "", t("printer.waiting")),
      make("ul", "list", null, ...p.jobs.map(j => make("li", "", null, make("div", "l-" + j.level, null,
        make("span", "name", j.document), make("span", "value", j.since && t("printer.since", { since: j.since }))))))),
    make("details", "", null, make("summary", "", t("printer.details")),
      make("p", "dim", [p.port, p.driver].filter(Boolean).join(" · "))));
}
