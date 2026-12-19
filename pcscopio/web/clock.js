"use strict";

/** Why is the time wrong? The time here, the most likely cause and every check made. */
function clockView() {
  const headline = make("h1"), now = make("p", "clock-now"), checks = make("ul", "sentences"), notes = make("div");
  page.append(headline, now, make("p", "note", t("clock.intro")), checks, notes);

  const draw = whenChanged(data => {
    headline.textContent = data.headline;
    now.textContent = data.time;
    checks.replaceChildren(...data.checks.map(c => make("li", "l-" + c.level, null,
      make("h2", "", c.title), make("p", "", c.detail))));
    notes.replaceChildren(...data.notes.map(n => make("p", "note", n)));
  });
  return data => { draw(data); return 10000; };
}
