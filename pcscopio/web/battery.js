"use strict";

/** Battery: how long it lasts, what drains it, and the batteries of wireless devices. */
function batteryView() {
  const headline = make("h1"), summary = make("section", "card health-card"), checks = make("ul", "sentences");
  const checksTitle = make("h2", "battery-title"), devices = make("section", "battery-devices"), notes = make("div", "health-notes");
  page.append(headline, make("p", "note", t("battery.intro")), summary, checksTitle, checks, devices, notes);

  const draw = whenChanged(data => {
    headline.textContent = data.headline;
    summary.hidden = !data.has_battery;
    if (data.has_battery) {
      const meter = make("meter", "battery-meter");
      Object.assign(meter, { min: 0, max: 100, low: 21, high: 50, optimum: 100, value: data.charge || 0 });
      meter.setAttribute("aria-label", t("battery.fact.charge"));
      summary.className = "card health-card l-" + (data.wear ? data.wear.level : "unknown");
      summary.replaceChildren(
        data.charge != null && meter,
        data.wear && make("h3", "health-title", data.wear.text),
        data.facts.length && make("dl", "health-facts", null,
          ...data.facts.map(([label, value]) => make("div", "", null, make("dt", "", label), make("dd", "", value)))),
        button("plain", t("battery.see_health"), () => open("health")));
    }
    checksTitle.textContent = data.checks_title;
    checksTitle.hidden = !data.checks.length;
    checks.replaceChildren(...data.checks.map(c => make("li", "l-" + c.level, null,
      make("h2", "", c.title), make("p", "", c.detail),
      c.link && button("plain battery-link", t("battery.see_graphics"), () => open(c.link)))));
    devices.replaceChildren(make("h2", "", data.devices_title),
      data.devices.length && make("ul", "battery-list", null, ...data.devices.map(d => make("li", "", null,
        make("span", "", null, make("strong", "", d.name), make("span", "category", " " + d.kind)),
        make("span", d.low ? "alert" : "battery-level", d.text)))),
      make("p", "note", data.devices_note));
    notes.replaceChildren(...data.notes.map(n => make("p", "note", n)));
  });
  return data => { draw(data); return 10000; };
}
