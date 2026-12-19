"use strict";

/** Why is there no sound? The checks first, then the programs using sound and every device. */
function soundView() {
  const headline = make("h1"), checks = make("ul", "sentences"), notes = make("div");
  const programs = make("section", "sound-part"), devices = make("div", "sound-devices");
  const tips = make("details", "sound-part");
  page.append(headline, make("p", "note", t("sound.intro")), checks, programs, devices, tips, notes);

  const draw = whenChanged(data => {
    headline.textContent = data.headline;
    checks.replaceChildren(...data.checks.map(c => make("li", "l-" + c.level, null,
      make("h2", "", c.title), make("p", "", c.detail))));
    programs.replaceChildren(make("h2", "", t("sound.programs")), data.programs.length
      ? make("ul", "list", null, ...data.programs.map(p => make("li", "", null, make("div", "l-" + p.level, null,
        make("span", "name", p.name), make("span", "value", p.state_text), p.device && make("small", "", p.device)))))
      : make("p", "dim", t("sound.no_programs")));
    devices.replaceChildren(soundDevices("sound.outputs", data.outputs), soundDevices("sound.inputs", data.inputs));
    tips.replaceChildren(make("summary", "", t("sound.still")),
      make("ul", "", null, ...data.tips.map(tip => make("li", "", tip))));
    notes.replaceChildren(...data.notes.map(n => make("p", "note", n)));
  });
  return data => { draw(data); return 3000; };
}

function soundDevices(title, list) {
  return list.length > 0 && make("section", "", null, make("h2", "", t(title)),
    make("ul", "list", null, ...list.map(d => make("li", "", null, make("div", d.state === "active" ? "" : "dim", null,
      make("span", "name", d.name), make("span", "value", null,
        d.default ? make("span", "sound-used", t("sound.default")) : null, d.state_text),
      make("small", "", [d.adapter, d.facts].filter(Boolean).join(" · ")))))));
}
