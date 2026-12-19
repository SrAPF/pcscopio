"use strict";

/** Programs you don't use: a list by sections, the biggest first, and a card that says how to uninstall one. */
function unusedView() {
  const headline = make("h1"), summary = make("p", "note"), intro = make("p", "note", t("unused.intro"));
  const left = make("div", "left"), card = make("section", "card"), notes = make("div", "unused-notes");
  const frame = make("div", "programs unused", null, left, card);
  page.append(headline, summary, intro, frame, notes);
  const rows = new Map();
  let programs = [], picked = null, before = 0;

  function choose(id) {
    const last = picked;
    if (id && !last) before = scrollY;
    picked = id;
    show();
    // On a phone the card takes the place of the list: going back returns to the same row.
    if (innerWidth > 860) return;
    scrollTo(0, id ? 0 : before);
    (id ? card.querySelector("h2") : rows.get(last))?.focus({ preventScroll: true });
  }

  function show() {
    const p = programs.find(x => x.id === picked);
    for (const [id, row] of rows) row.setAttribute("aria-pressed", id === picked);
    frame.classList.toggle("open", !!p);
    card.classList.toggle("empty", !p);
    card.replaceChildren(...p ? unusedCard(p, () => choose(null)) : [make("p", "dim", t("unused.pick"))]);
  }

  const draw = whenChanged(data => {
    headline.textContent = data.headline;
    summary.textContent = data.summary;
    notes.replaceChildren(...data.notes.map(n => make("p", "note", n)));
    programs = data.sections.flatMap(s => s.programs);
    rows.clear();
    left.replaceChildren(...data.sections.map(s => {
      const list = make("ul", "list", null, ...s.programs.map(p => {
        const row = button("", null, () => choose(p.id));
        row.append(make("span", "name", p.name), make("span", "value", p.size ? p.size_text : ""));
        rows.set(p.id, row);
        return make("li", "", null, row);
      }));
      const heading = [make("h2", "", s.title), make("p", "note", s.note)];
      // What was used lately matters least: it stays folded.
      return s.id === "used"
        ? make("details", "unused-used", null, make("summary", "", `${s.title} (${s.programs.length})`), heading[1], list)
        : make("section", "", null, ...heading, list);
    }));
    if (!programs.some(p => p.id === picked)) picked = null;
    show();
  });
  return data => { draw(data); return 600000; };
}

function unusedCard(p, close) {
  const name = make("h2", "", p.name);
  name.tabIndex = -1;
  return [
    button("back", "← " + t("ui.back"), close),
    make("div", "", null, name, p.publisher && make("p", "category", p.publisher)),
    make("p", "what", p.size_text),
    make("p", "", p.when),
    p.installed_text && make("p", "dim", p.installed_text),
    make("div", "", null, make("h3", "", t("unused.how_title")), make("p", "", p.how)),
  ].filter(Boolean);
}
