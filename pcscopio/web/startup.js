"use strict";

/** What starts on its own? A list by sections, with what matters first, and a card for the chosen program. */
function startupView() {
  const headline = make("h1"), summary = make("p", "note"), system = make("p", "note"), notice = make("p", "note");
  const left = make("div", "left"), card = make("section", "card");
  const frame = make("div", "programs startup", null, left, card);
  page.append(headline, summary, frame, system, notice);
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
    card.replaceChildren(...p ? startupCard(p, () => choose(null)) : [make("p", "dim", t("startup.pick"))]);
  }

  const draw = whenChanged(data => {
    headline.textContent = data.headline;
    summary.textContent = data.summary;
    summary.hidden = !data.summary;
    system.textContent = data.system;
    notice.textContent = data.notice;
    notice.hidden = !data.notice;
    programs = data.sections.flatMap(s => s.programs);
    rows.clear();
    left.replaceChildren(...data.sections.map(s => make("section", "", null, make("h2", "", s.title),
      make("ul", "list", null, ...s.programs.map(p => {
        const row = button(p.warnings.length ? "warned" : "", null, () => choose(p.id));
        row.append(make("span", "name", p.name), make("span", "value", s.id === "off" || p.leftover ? "" : p.when[0]));
        rows.set(p.id, row);
        return make("li", "", null, row);
      })))));
    show();
  });
  return data => { draw(data); return 30000; };
}

function startupCard(p, close) {
  const block = (title, lines) => lines.length && make("div", "", null, make("h3", "", title),
    ...lines.map(line => make("p", "", line)));
  const name = make("h2", "", p.name);
  name.tabIndex = -1;
  return [
    button("back", "← " + t("ui.back"), close),
    make("div", "", null, name, p.category_text && make("p", "category", p.category_text)),
    ...p.warnings.map(w => make("p", "alert", w)),
    make("p", "what", p.what),
    ...p.notes.map(n => make("p", "", n)),
    block(t("startup.starts"), p.when),
    block(t("startup.advice"), [p.advice]),
    block(p.how_title, p.how),
    make("details", "", null, make("summary", "", t("ui.technical")),
      make("h3", "", t("startup.commands")), make("ul", "", null, ...p.commands.map(c => make("li", "", c)))),
  ].filter(Boolean);
}
