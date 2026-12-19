"use strict";

/** Environment variables besides PATH: what looks wrong, then every variable with a card that explains it. */
function variablesView() {
  const headline = make("h1"), problems = make("ul", "sentences variables-problems");
  const left = make("ul", "list variables-list"), card = make("section", "card");
  const frame = make("div", "programs variables-frame", null,
    make("section", "left", null, make("h2", "", t("variables.list_title")), left), card);
  const notes = make("div"), how = make("div", "variables-how");
  page.append(headline, make("p", "note", t("variables.intro")),
    make("p", "note", null, t("variables.path_note") + " ",
      button("plain", t("variables.path_button"), () => open("path"))),
    problems, frame, how, notes);
  const rows = new Map();
  let variables = [], picked = null, before = 0;

  function choose(name) {
    const last = picked;
    if (name && !last) before = scrollY;
    picked = name;
    show();
    if (innerWidth > 860 && name) return card.scrollIntoView({ block: "nearest" });
    if (innerWidth > 860) return;
    scrollTo(0, name ? frame.offsetTop : before);
    (name ? card.querySelector("h2") : rows.get(last))?.focus({ preventScroll: true });
  }

  function show() {
    const v = variables.find(x => x.name === picked);
    for (const [name, row] of rows) row.setAttribute("aria-pressed", name === picked);
    frame.classList.toggle("open", !!v);
    card.classList.toggle("empty", !v);
    card.replaceChildren(...v ? variablesCard(v, () => choose(null)) : [make("p", "dim", t("variables.pick"))]);
  }

  const draw = whenChanged(data => {
    headline.textContent = data.headline;
    problems.replaceChildren(...data.problems.map(p => make("li", p.level === "info" ? "l-unknown" : "l-" + p.level,
      null, make("h2", "", p.title), make("p", "", p.detail),
      button("plain", p.name, () => choose(p.name)))));
    problems.hidden = !data.problems.length;
    const warned = new Set(data.problems.filter(p => p.level !== "info").map(p => p.name));
    variables = data.variables;
    if (picked && !variables.some(v => v.name === picked)) picked = null;
    rows.clear();
    left.replaceChildren(...variables.map(v => {
      const row = button(warned.has(v.name) ? "warned" : "", null, () => choose(v.name));
      row.append(make("span", "name", v.name), make("small", "variables-where", v.where));
      rows.set(v.name, row);
      return make("li", "", null, row);
    }));
    how.replaceChildren(...data.how.map(line => make("p", "", line)));
    notes.replaceChildren(...data.notes.map(n => make("p", "note", n)));
    show();
  });
  return data => { draw(data); return 30000; };
}

function variablesCard(v, close) {
  const name = make("h2", "", v.name);
  name.tabIndex = -1;
  return [
    button("back", "← " + t("ui.back"), close),
    make("div", "", null, name, make("p", "category", `${t("variables.where_title")}: ${v.where}`)),
    make("p", v.secret ? "dim" : "variables-value", v.value),
    ...v.raws.map(r => make("p", "dim variables-raw", r)),
    make("p", "what", v.what),
    ...v.notes.map(n => make("p", "", n)),
  ];
}
