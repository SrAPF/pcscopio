"use strict";

/** Network drives: each one, whether it answers and how to disconnect it; then the network locations. */
function drivesView() {
  const headline = make("h1"), findings = make("ul", "sentences"), list = make("ul", "sentences");
  const shortcuts = make("section", "drives-shortcuts"), notes = make("div");
  page.append(headline, make("p", "note", t("drives.intro")), findings, list, shortcuts, notes);

  const draw = whenChanged(data => {
    headline.textContent = data.headline;
    findings.replaceChildren(...data.findings.map(f => make("li", "l-" + f.level, null,
      make("h2", "", f.title), make("p", "", f.detail))));
    findings.hidden = !data.findings.length;
    list.replaceChildren(...data.drives.map(d => make("li", "l-" + d.level, null,
      make("h2", "drives-name", d.name), make("p", "", d.detail), d.facts && make("small", "drives-facts", d.facts))));
    list.hidden = !data.drives.length;
    shortcuts.replaceChildren(...(data.shortcuts.length ? [make("h2", "", data.shortcuts_title),
      make("ul", "list", null, ...data.shortcuts.map(s => make("li", "", null, make("div", "", null,
        make("span", "name", s.name), make("small", "", s.target)))))] : []));
    notes.replaceChildren(...data.notes.map(n => make("p", "note", n)));
  });
  return data => { draw(data); return 30000; };
}
