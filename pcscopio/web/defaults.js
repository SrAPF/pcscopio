"use strict";

/** Opens with: the program behind each common kind of file and link, what stands out first, and how to change it. */
function defaultsView() {
  const headline = make("h1"), summary = make("p", "note"), findings = make("ul", "sentences");
  const sections = make("div"), notes = make("div");
  page.append(headline, summary, findings, sections, notes);

  const draw = whenChanged(data => {
    headline.textContent = data.headline;
    summary.textContent = data.summary;
    summary.hidden = !data.summary;
    findings.replaceChildren(...data.findings.map(f => make("li", "", f)));
    findings.hidden = !data.findings.length;
    sections.replaceChildren(...data.sections.map(s => make("section", "", null, make("h2", "", s.title),
      make("ul", "list", null, ...s.rows.map(r => make("li", "", null,
        make("div", r.warn ? "warned" : "", null, make("span", "name", r.what), make("span", "value", r.program),
          r.state && make("small", "defaults-wide", r.state), r.path && make("small", "defaults-wide", r.path))))))));
    notes.replaceChildren(...data.notes.map(n => make("p", "note", n)));
  });
  return data => { draw(data); return 60000; };
}
