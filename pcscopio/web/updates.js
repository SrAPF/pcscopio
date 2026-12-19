"use strict";

/** What did each update bring? The state first, then one folded group per kind of update, the newest first. */
function updatesView() {
  const headline = make("h1"), facts = make("dl", "health-facts updates-facts"), rows = make("ul", "sentences");
  const groups = make("div", "cleanable updates"), notes = make("div");
  page.append(headline, make("p", "note", t("updates.intro")), facts, rows, groups, notes);

  const item = i => make("li", "", null, make("div", "", null,
    make("span", "updates-title", i.title), make("span", "value", i.date),
    (i.code || i.link) && make("small", "updates-extra",
      i.code ? t("updates.code", { code: i.code }) + (i.why ? ": " + i.why : "") : i.link)));

  const draw = whenChanged(data => {
    headline.textContent = data.headline;
    facts.replaceChildren(...data.facts.map(([label, value]) =>
      make("div", "", null, make("dt", "", label), make("dd", "", value))));
    rows.replaceChildren(...data.rows.map(r => make("li", "l-" + r.level, null,
      make("h2", "", r.title), make("p", "", r.detail),
      r.items.length && make("ul", "list", null, ...r.items.map(item)),
      r.items.length && VIEWS.error && button("plain", t("updates.go.error"), () => open("error")))));
    groups.replaceChildren(...data.groups.map(g => make("details", "", null,
      make("summary", "", null, make("span", "name", g.title),
        make("span", "value", `${g.count_text} · ${t("updates.latest")} ${g.last}`)),
      make("p", "", g.explain),
      make("ul", "list", null, ...g.items.map(item)),
      g.more && make("p", "note", g.more))));
    notes.replaceChildren(...data.notes.map(n => make("p", "note", n)));
  });
  return data => { draw(data); return 600000; };
}
