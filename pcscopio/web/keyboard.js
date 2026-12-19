"use strict";

/** Why does it type the wrong characters? The most likely cause, every check, the layouts and their shortcuts. */
function keyboardView() {
  const headline = make("h1"), checks = make("ul", "sentences"), layouts = make("section", "keyboard-part");
  const shortcuts = make("section", "keyboard-part"), notes = make("div");
  page.append(headline, make("p", "note", t("keyboard.intro")), checks, layouts, shortcuts, notes);

  const draw = whenChanged(data => {
    headline.textContent = data.headline;
    checks.replaceChildren(...data.checks.map(c => make("li", "l-" + c.level, null,
      make("h2", "", c.title), make("p", "", c.detail))));
    layouts.replaceChildren(...(data.layouts.length ? [make("h2", "", t("keyboard.layouts")),
      make("ul", "list", null, ...data.layouts.map(x => make("li", "", null, make("div", "", null,
        make("span", "name", x.name),
        make("span", "value", null, x.now && make("span", "keyboard-now", t("keyboard.now"))),
        make("small", "", [x.language, x.code].filter(Boolean).join(" · "))))))] : []));
    shortcuts.replaceChildren(...(data.shortcuts.length ? [make("h2", "", t("keyboard.shortcuts")),
      make("ul", "", null, ...data.shortcuts.map(s => make("li", "", s)))] : []));
    notes.replaceChildren(...data.notes.map(n => make("p", "note", n)));
  });
  return data => { draw(data); return 3000; };
}
