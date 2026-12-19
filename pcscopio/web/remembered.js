"use strict";

/** Saved Wi-Fi: every network this computer remembers, the risky ones first, and how to forget one. */
function rememberedView() {
  const headline = make("h1"), summary = make("p", "note"), sections = make("div"), notes = make("div");
  page.append(headline, summary, sections, notes);

  const draw = whenChanged(data => {
    headline.textContent = data.headline;
    summary.textContent = data.summary;
    summary.hidden = !data.summary;
    sections.replaceChildren(...data.sections.map(s => make("section", "remembered-group", null,
      make("h2", "", s.title), make("p", "note", s.note),
      make("ul", "list", null, ...s.networks.map(n => make("li", "", null,
        make("div", s.id === "risky" || s.id === "old" ? "warned" : "", null,
          make("span", "name", n.name), make("span", "value", n.security),
          n.tags && make("small", "", n.tags), n.ssid && make("small", "", n.ssid))))))));
    notes.replaceChildren(...data.notes.map(n => make("p", "note", n)));
  });
  return data => { draw(data); return 60000; };
}
