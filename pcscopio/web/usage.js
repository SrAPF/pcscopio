"use strict";

/** When was it used? One line per day, from midnight to midnight, coloured by on, asleep and off. */
function usageView() {
  const headline = make("h1"), days = make("div", "usage-days"), facts = make("dl", "usage-facts");
  const more = button("plain", "", () => { all = !all; drawDays(); });
  const unexpected = make("section", "usage-unexpected"), notes = make("div");
  const key = make("div", "legend usage-legend", null, make("p", "", t("usage.drawing")),
    ...["on", "asleep", "off", "unknown"].map(s => make("span", "usage-" + s, t("usage.state." + s))));
  page.append(headline, make("p", "note", t("usage.intro")), days, key, more, facts, unexpected, notes);
  let rows = [], all = false;

  function drawDays() {
    const shown = all ? rows : rows.slice(0, 7);
    days.replaceChildren(...shown.map(row => {
      const bar = svg("svg", { viewBox: "0 0 1440 20", preserveAspectRatio: "none", role: "img" });
      bar.setAttribute("aria-label", `${row.label}: ${row.on_text}`);
      for (const [a, b, state] of row.pieces) {
        bar.append(svg("rect", { class: "usage-" + state, x: a, y: state === "off" ? 9 : 0, width: b - a,
          height: state === "off" ? 2 : 20 }));
      }
      return make("div", "usage-row" + (row.today ? " today" : ""), null, make("span", "usage-label", row.label),
        bar, make("span", "value", row.on_text));
    }), make("div", "usage-row usage-axis", null, make("span"),
      make("div", "", null, ...["0", "6", "12", "18", "24"].map(h => make("span", "", h + " h"))), make("span")));
    more.textContent = t(all ? "usage.show_less" : "usage.show_more");
    more.hidden = rows.length <= 7;
  }

  const draw = whenChanged(data => {
    headline.textContent = data.headline;
    rows = data.days;
    drawDays();
    key.hidden = !rows.length;
    facts.replaceChildren(...data.facts.map(([label, value]) =>
      make("div", "", null, make("dt", "", label), make("dd", "", value))));
    unexpected.hidden = !data.unexpected.length;
    unexpected.replaceChildren(make("h2", "", t("usage.unexpected")),
      make("ul", "", null, ...data.unexpected.map(u => make("li", "", u.when))), make("p", "note", data.unexpected_detail),
      button("plain", t("ui.tab.events"), () => open("events")));
    notes.replaceChildren(...data.notes.map(n => make("p", "note", n)));
  });
  return data => { draw(data); return 300000; };
}
