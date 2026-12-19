"use strict";

/** What does each browser extension see? A list by browser, and a card for the chosen extension. */
function extensionsView() {
  const headline = make("h1"), summary = make("p", "note"), note = make("p", "note");
  const left = make("div", "left"), card = make("section", "card");
  const frame = make("div", "programs extensions", null, left, card);
  page.append(headline, summary, frame, note);
  const rows = new Map();
  let all = [], picked = null, before = 0;

  function choose(id) {
    const last = picked;
    if (id && !last) before = scrollY;
    picked = id;
    show();
    if (innerWidth > 860) return;
    scrollTo(0, id ? 0 : before);
    (id ? card.querySelector("h2") : rows.get(last))?.focus({ preventScroll: true });
  }

  function show() {
    const e = all.find(x => x.id === picked);
    for (const [id, row] of rows) row.setAttribute("aria-pressed", id === picked);
    frame.classList.toggle("open", !!e);
    card.classList.toggle("empty", !e);
    card.replaceChildren(...e ? extensionsCard(e, () => choose(null)) : [make("p", "dim", t("extensions.pick"))]);
  }

  const draw = whenChanged(data => {
    headline.textContent = data.headline;
    summary.textContent = data.summary;
    summary.hidden = !data.summary;
    note.textContent = data.note;
    all = data.browsers.flatMap(b => b.extensions);
    if (picked && !all.some(e => e.id === picked)) picked = null;
    rows.clear();
    left.replaceChildren(...data.browsers.map(b => make("section", "", null, make("h2", "", b.title),
      make("ul", "list", null, ...b.extensions.map(e => {
        const row = button(e.level === "ok" ? "" : "warned", null, () => choose(e.id));
        row.append(make("span", "name", e.name), make("span", "value", e.summary));
        rows.set(e.id, row);
        return make("li", "", null, row);
      })))));
    show();
  });
  return data => { draw(data); return 60000; };
}

function extensionsCard(e, close) {
  const name = make("h2", "", e.name);
  name.tabIndex = -1;
  return [
    button("back", "← " + t("ui.back"), close),
    make("div", "", null, name, ...e.facts.map(f => make("p", "category", f))),
    ...e.warnings.map(w => make("p", "alert", w)),
    make("p", "what", e.what),
    e.can.length && make("div", "", null, make("h3", "", t("extensions.can_title")),
      make("ul", "extensions-can", null, ...e.can.map(c => make("li", "", c)))),
    make("div", "", null, make("h3", "", t("extensions.how_title")), make("p", "", e.how)),
    e.link && button("plain", t("extensions.see_hijack"), () => open(e.link)),
    make("details", "", null, make("summary", "", t("ui.technical")),
      make("ul", "", null, ...e.technical.map(x => make("li", "", x)))),
  ].filter(Boolean);
}
