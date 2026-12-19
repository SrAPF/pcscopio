"use strict";

/** Devices with problems: one card for each device Windows marks, with what it means and what to do. */
function problemsView() {
  const headline = make("h1"), intro = make("p", "note"), cards = make("div", "health");
  const firmware = make("section", "problems-firmware"), notes = make("div", "health-notes");
  page.append(headline, intro, cards, firmware, notes);

  const draw = whenChanged(data => {
    headline.textContent = data.headline;
    intro.textContent = data.intro;
    cards.replaceChildren(...data.devices.map(problemsCard));
    firmware.hidden = !data.firmware.length;
    firmware.replaceChildren(make("h2", "", data.firmware_title), make("ul", "", null,
      ...data.firmware.map(line => make("li", "", line))));
    notes.replaceChildren(...data.notes.map(n => make("p", "note", n)));
  });
  return data => { draw(data); return 15000; };
}

function problemsCard(d) {
  const facts = d.technical.map(([label, value]) =>
    make("div", "", null, make("dt", "", label), make("dd", "", value)));
  return make("section", "card health-card problems-card l-" + d.level, null,
    make("h2", "", d.name),
    make("h3", "health-title", d.title),
    make("div", "", null, make("h3", "", t("problems.what_to_do")), make("p", "", d.advice)),
    make("details", "", null, make("summary", "", t("problems.technical")),
      make("dl", "health-facts", null, ...facts)));
}
