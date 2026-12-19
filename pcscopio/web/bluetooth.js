"use strict";

/** Bluetooth: is it on, which paired devices are connected, and which haven't been used in months. */
function bluetoothView() {
  const headline = make("h1"), intro = make("p", "note", t("bluetooth.intro")), radio = make("p", "bluetooth-radio");
  const cards = make("div", "health"), notes = make("div", "health-notes");
  page.append(headline, intro, radio, cards, notes);

  const draw = whenChanged(data => {
    headline.textContent = data.headline;
    const help = data.radio_state === "problem" && button("plain", t("bluetooth.see_problems"), () => open("problems"));
    radio.replaceChildren(...[make("span", "", data.radio), help].filter(Boolean));
    cards.replaceChildren(...data.devices.map(d => {
      const level = d.warning ? "l-critical" : d.connected ? "l-ok" : d.old ? "l-warning" : "l-unknown";
      return make("section", "card health-card " + level, null,
        make("div", "", null, make("h2", "", d.name), make("p", "category", d.kind)),
        make("h3", "health-title", d.state),
        d.battery_text && make("p", d.battery_low ? "alert" : "category", d.battery_text),
        d.warning && make("p", "alert", d.warning),
        d.facts.length && make("dl", "health-facts", null,
          ...d.facts.map(([label, value]) => make("div", "", null, make("dt", "", label), make("dd", "", value)))));
    }));
    notes.replaceChildren(...data.notes.map(n => make("p", "note", n)));
  });
  return data => { draw(data); return 15000; };
}
