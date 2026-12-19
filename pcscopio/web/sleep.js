"use strict";

/** Why won't it sleep? What stops it first, then the settings in use. */
function sleepView() {
  const headline = make("h1"), checks = make("ul", "sentences"), facts = make("section", "sleep-facts");
  const notes = make("div");
  page.append(headline, make("p", "note", t("sleep.intro")), checks, facts, notes);

  const draw = whenChanged(data => {
    headline.textContent = data.headline;
    checks.replaceChildren(...data.checks.map(c => make("li", "l-" + c.level, null,
      make("h2", "", c.title), make("p", "", c.detail))));
    facts.hidden = !data.facts.length;
    facts.replaceChildren(make("h2", "", t("sleep.facts")), make("dl", "health-facts", null,
      ...data.facts.map(([label, value]) => make("div", "", null, make("dt", "", label), make("dd", "", value)))));
    notes.replaceChildren(...data.notes.map(n => make("p", "note", n)));
  });
  return data => { draw(data); return 15000; };
}
