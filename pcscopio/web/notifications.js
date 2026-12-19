"use strict";

/** Notifications: the programs that may send them, the silenced ones, and the websites browsers let send them. */
function notificationsView() {
  const headline = make("h1"), summary = make("p", "note"), findings = make("ul", "sentences");
  const sections = make("div"), sites = make("section"), notes = make("div");
  page.append(headline, summary, findings, sites, sections, notes);
  const folded = new Set(["windows", "off"]);

  const draw = whenChanged(data => {
    headline.textContent = data.headline;
    summary.textContent = data.summary;
    summary.hidden = !data.summary;
    findings.replaceChildren(...data.findings.map(f => make("li", "", f)));
    findings.hidden = !data.findings.length;
    sites.replaceChildren(...data.browsers.length ? [make("h2", "", data.sites_title),
      ...data.browsers.map(b => make("div", "", null, make("h3", "", b.label),
        make("ul", "list", null, ...b.sites.map(s => make("li", "", null,
          make("div", "", null, make("span", "name", s))))),
        make("p", "note", b.how)))] : data.sites_none ? [make("p", "note", data.sites_none)] : []);
    sites.hidden = !sites.childElementCount;
    sections.replaceChildren(...data.sections.map(s => {
      const list = make("ul", "list", null, ...s.apps.map(a => make("li", "", null,
        make("div", "", null, make("span", "name", a.name), make("span", "value", a.when),
          a.details && make("small", "notifications-wide", a.details),
          a.id && make("small", "notifications-wide", a.id)))));
      const box = make("details", "notifications-group", null, make("summary", "", s.title),
        make("p", "note", s.note), s.apps.length ? list : "");
      box.open = !folded.has(s.id);
      box.addEventListener("toggle", () => box.open ? folded.delete(s.id) : folded.add(s.id));
      return box;
    }));
    notes.replaceChildren(...data.notes.map(n => make("p", "note", n)));
  });
  return data => { draw(data); return 60000; };
}
