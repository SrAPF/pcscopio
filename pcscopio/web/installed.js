"use strict";

/** Just installed: what arrived lately, newest first, with what arrived at the same moment shown under it. */
function installedView() {
  const headline = make("h1"), intro = make("p", "note"), list = make("ul", "installed-list");
  const notes = make("div", "installed-notes"), links = make("p", "installed-links");
  page.append(headline, intro, list, notes, links);

  function thing(r, main) {
    const how = make("details", "", null, make("summary", "", t("installed.how_title")), make("p", "", r.how));
    return make(main ? "div" : "li", main ? "installed-main" : "installed-sub", null,
      make("div", "installed-top", null, make(main ? "h2" : "span", "name", r.name), make("span", "installed-kind", r.kind)),
      make("p", "dim", [r.when, r.publisher].filter(Boolean).join(" · ")),
      r.part && make("p", "note", r.part), how);
  }

  function batch(label, rows) {
    return rows.length && make("div", "installed-batch", null, make("p", "", label),
      make("ul", "", null, ...rows.map(r => thing(r, false))));
  }

  const draw = whenChanged(data => {
    headline.textContent = data.headline;
    intro.textContent = data.intro;
    list.replaceChildren(...data.groups.map(g => make("li", "", null, thing(g.main, true),
      batch(t("installed.also"), g.others), batch(g.together, g.extras),
      g.extras_note && make("p", "note installed-extras", g.extras_note))));
    notes.replaceChildren(...data.notes.map(n => make("p", "note", n)));
    const screens = data.system === "windows" ? ["unused", "startup", "services", "updates"] : ["unused", "startup"];
    links.replaceChildren(...screens.map(s => button("plain", t("ui.tab." + s), () => open(s))));
  });
  return data => { draw(data); return 600000; };
}
