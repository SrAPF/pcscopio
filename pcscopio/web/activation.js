"use strict";

/** Is this Windows activated? One row for Windows, then its activation server, activator leftovers and Office. */
function activationView() {
  const headline = make("h1"), rows = make("ul", "sentences"), notes = make("div");
  page.append(headline, make("p", "note", t("activation.intro")), rows, notes);

  const draw = whenChanged(data => {
    headline.textContent = data.headline;
    rows.replaceChildren(...data.rows.map(r => make("li", "l-" + r.level, null,
      make("h2", "", r.title), r.detail && make("p", "", r.detail),
      r.facts.length && make("dl", "health-facts activation-facts", null, ...r.facts.map(([label, value]) =>
        make("div", "", null, make("dt", "", label), make("dd", "activation-value", value)))),
      r.tip && make("p", "tip", r.tip),
      r.link && VIEWS[r.link] && button("plain", t("activation.go." + r.link), () => open(r.link)))));
    notes.replaceChildren(...data.notes.map(n => make("p", "note", n)));
  });
  return data => { draw(data); return 300000; };
}
