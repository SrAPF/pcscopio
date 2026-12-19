"use strict";

/** Sources: one group per place programs came from, what that place means for updates and trust, and its list. */
function sourcesView() {
  const headline = make("h1"), sections = make("div"), links = make("p", "sources-links"), notes = make("div");
  page.append(headline, make("p", "note", t("sources.intro")), sections, links, notes);

  const draw = whenChanged(data => {
    headline.textContent = data.headline;
    sections.replaceChildren(...data.sections.map(s => {
      const wide = s.items.some(i => i.detail.length > 40);
      const list = s.items.length && make("ul", "list", null, ...s.items.map(i => make("li", "", null,
        make("div", "", null, make("span", "name", i.name), i.detail && make("small", "", i.detail)))));
      const box = make("section", "sources-group" + (wide ? " sources-wide" : ""), null,
        make("h2", "", s.title), make("p", "note", s.meaning));
      if (list && s.fold) box.append(make("details", "", null, make("summary", "", t("sources.show")), list));
      else if (list) box.append(list);
      return box;
    }));
    links.replaceChildren(...data.links.filter(v => VIEWS[v])
      .map(v => button("plain", t("sources.go." + v), () => open(v))));
    notes.replaceChildren(...data.notes.map(n => make("p", "note", n)));
  });
  return data => { draw(data); return 600000; };
}
