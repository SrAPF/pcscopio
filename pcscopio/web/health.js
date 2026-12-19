"use strict";

/** How healthy are the disks and the battery? One card for each, with a drawing for the battery and SSD life. */
function healthView() {
  const headline = make("h1"), intro = make("p", "note", t("health.intro"));
  const cards = make("div", "health"), notes = make("div", "health-notes");
  page.append(headline, intro, cards, notes);

  const draw = whenChanged(data => {
    headline.textContent = data.headline;
    cards.replaceChildren(...data.disks.map(healthCard), ...(data.battery ? [healthCard(data.battery)] : []));
    notes.replaceChildren(...data.notes.map(n => make("p", "note", n)));
  });
  return data => { draw(data); return 60000; };
}

function healthCard(c) {
  const facts = make("dl", "health-facts", null,
    ...c.facts.map(([label, value]) => make("div", "", null, make("dt", "", label), make("dd", "", value))));
  return make("section", "card health-card l-" + c.level, null,
    make("div", "", null, make("h2", "", c.name), make("p", "category", c.model ? `${c.type}, ${c.model}` : "")),
    c.kind === "battery" ? batteryDrawing(c) : c.used != null && lifeBar(c),
    make("h3", "health-title", c.title),
    make("p", "", c.detail),
    c.facts.length && facts);
}

/** The outline is the battery when new; the solid part, what it holds now; the bright part, its charge. */
function batteryDrawing(c) {
  const W = 260, H = 70, kept = c.health == null ? 1 : c.health / 100;
  const drawing = svg("svg", { viewBox: `0 0 ${W + 16} ${H + 30}`, class: "battery" });
  drawing.append(
    svg("rect", { class: "shell", x: 1, y: 1, width: W, height: H, rx: 8 }),
    svg("rect", { class: "shell", x: W + 3, y: H / 2 - 12, width: 10, height: 24, rx: 3 }),
    svg("rect", { class: "kept", x: 6, y: 6, width: (W - 10) * kept, height: H - 10, rx: 4 }));
  if (c.charge != null) {
    drawing.append(svg("rect", { class: "charge", x: 6, y: 6, width: (W - 10) * kept * c.charge / 100, height: H - 10, rx: 4 }));
  }
  const label = (text, x, anchor) => {
    const e = svg("text", { x, y: H + 22, "text-anchor": anchor });
    e.textContent = text;
    return e;
  };
  if (c.health != null) {
    drawing.append(label(`${t("health.battery.now")} ${c.health_text}`, Math.max(6 + (W - 10) * kept, 90), "end"),
      label(t("health.battery.new"), W, "end"));
    if (kept > 0.8) drawing.lastChild.remove(); // too close to the other label to read both
  }
  drawing.setAttribute("role", "img");
  drawing.setAttribute("aria-label", c.title);
  const box = make("div", "battery-box", null, drawing, make("p", "note", t("health.drawing")));
  return box;
}

function lifeBar(c) {
  const meter = make("meter");
  Object.assign(meter, { min: 0, max: 100, low: 80, high: 99, optimum: 0, value: Math.min(c.used, 100) });
  meter.setAttribute("aria-label", t("health.life_label"));
  return make("div", "life", null, make("div", "life-label", null, make("span", "", t("health.life_label")),
    make("span", "", c.used_text)), meter);
}
