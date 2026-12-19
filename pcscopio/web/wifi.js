"use strict";

/** How good is your Wi-Fi? The connection, what to do about it, and the networks around. */
function wifiView() {
  const headline = make("h1"), summary = make("p", "note"), body = make("div", "wifi");
  page.append(headline, make("p", "note", t("wifi.intro")), summary, body);

  const draw = whenChanged(data => {
    headline.textContent = data.headline;
    summary.textContent = data.summary;
    summary.hidden = !data.summary;
    const c = data.connection;
    body.replaceChildren(...[
      c && wifiCard(c),
      data.advice.length && make("section", "", null, make("h2", "", t("wifi.advice_title")),
        make("ul", "sentences", null, ...data.advice.map(a => make("li", "l-" + a.level, null,
          make("h2", "", a.title), make("p", "", a.detail))))),
      data.networks.length && make("section", "wifi-nearby", null, make("h2", "", t("wifi.nearby")),
        make("p", "note", t("wifi.nearby_note")),
        make("ul", "list", null, ...data.networks.map(n => {
          const tag = n.mine ? t("wifi.tag.mine") : n.shares ? t("wifi.tag.shares") : "";
          return make("li", "", null, make("div", n.mine ? "wifi-mine" : n.shares ? "wifi-shares" : "", null,
            make("span", "name", n.name, tag && make("small", "", tag)),
            make("span", "value", `${n.signal_text} · ${n.where}`), wifiBars(n.quality)));
        }))),
      ...data.notes.map(n => make("p", "note", n)),
    ].filter(Boolean));
  });
  return data => { draw(data); return 10000; };
}

function wifiCard(c) {
  return make("section", "card wifi-card l-" + c.level, null,
    make("h2", "", c.name),
    c.quality != null && wifiMeter(c),
    make("dl", "health-facts", null,
      ...c.facts.map(([label, value]) => make("div", "", null, make("dt", "", label), make("dd", "", value)))));
}

function wifiMeter(c) {
  const meter = make("meter");
  Object.assign(meter, { min: 0, max: 100, low: 50, high: 66, optimum: 100, value: c.quality });
  meter.setAttribute("aria-label", t("wifi.fact.signal"));
  return make("div", "life", null, make("div", "life-label", null, make("span", "", t("wifi.fact.signal")),
    make("span", "", c.quality_text)), meter);
}

/** Four bars, filled by strength. The words beside them say the same. */
function wifiBars(quality) {
  const box = make("span", "wifi-bars");
  box.setAttribute("aria-hidden", "true");
  const filled = quality == null ? 0 : quality >= 90 ? 4 : quality >= 66 ? 3 : quality >= 50 ? 2 : 1;
  for (let i = 0; i < 4; i++) box.append(make("i", i < filled ? "on" : ""));
  return box;
}
