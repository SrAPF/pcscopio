"use strict";

/** Odd certificates: only the root certificates that are not on the usual lists, with what each one is. */
function certificatesView() {
  const headline = make("h1"), summary = make("p", "note"), intro = make("p", "note", t("certificates.intro"));
  const list = make("ul", "sentences certificates-list"), notes = make("div");
  page.append(headline, summary, intro, list, notes);

  const draw = whenChanged(data => {
    headline.textContent = data.headline;
    summary.textContent = data.summary;
    list.replaceChildren(...data.certificates.map(c => make("li", "l-" + c.level, null,
      make("h2", "", c.name), make("p", "category", c.kind_text),
      ...c.lines.map(l => make("p", "tip", l)),
      make("details", "", null, make("summary", "", t("certificates.how_title")),
        make("p", "", c.how),
        make("dl", "certificates-facts", null, ...c.facts.map(([label, value]) =>
          make("div", "", null, make("dt", "", label), make("dd", "", value))))))));
    if (!data.certificates.length) {
      list.replaceChildren(make("li", "l-ok", null, make("p", "", t("certificates.empty"))));
    }
    notes.replaceChildren(...data.notes.map(n => make("p", "note", n)), make("p", "note", data.source));
  });
  return data => { draw(data); return 300000; };
}
