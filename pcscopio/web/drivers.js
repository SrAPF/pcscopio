"use strict";

/** Drivers: the ones worth a look, then every device grouped by kind, each with its driver. */
function driversView() {
  const headline = make("h1"), intro = make("p", "note"), kernel = make("p"), findings = make("ul", "sentences");
  const groups = make("section", "drivers-groups"), notes = make("div"), links = make("p", "drivers-links");
  page.append(headline, intro, kernel, findings, groups, notes, links);

  const draw = whenChanged(data => {
    headline.textContent = data.headline;
    intro.textContent = data.intro;
    kernel.textContent = data.kernel;
    kernel.hidden = !data.kernel;
    findings.replaceChildren(...data.findings.map(f => make("li", "l-" + f.level, null,
      make("h2", "", f.title), make("p", "", f.detail), f.facts && make("small", "drivers-facts", f.facts),
      f.link && button("plain", t("drivers.see." + f.link), () => open(f.link)))));
    groups.replaceChildren(...(data.groups.length ? [make("h2", "", t("drivers.all"))] : []),
      ...data.groups.map(g => make("details", "", null, make("summary", "", `${g.name} (${g.items.length})`),
        make("ul", "list", null, ...g.items.map(x => make("li", "", null,
          make("div", x.flag ? "l-warning drivers-flagged" : "", null,
            make("span", "name", x.name), make("small", "", x.facts))))))));
    notes.replaceChildren(...data.notes.map(n => make("p", "note", n)));
    links.replaceChildren(...data.links.map(v => button("plain", t("drivers.see." + v), () => open(v))));
  });
  return data => { draw(data); return 60000; };
}
