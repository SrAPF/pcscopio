"use strict";

/** The PATH explained: what it is, what to fix, the folders in order with a card for each, and how to edit it. */
function pathView() {
  const headline = make("h1"), summary = make("p", "note"), problems = make("ul", "sentences path-problems");
  const hiding = make("p", "note");
  const left = make("ol", "list path-folders"), card = make("section", "card");
  const frame = make("div", "programs path-frame", null,
    make("section", "", null, make("h2", "", t("path.folders_title")), left), card);
  const how = make("ol", "path-how");
  page.append(headline, make("p", "path-intro", t("path.intro")), summary, problems, hiding, frame,
    make("section", "path-edit", null, make("h2", "", t("path.how_title")), how));
  const rows = new Map();
  let folders = [], picked = null, before = 0;

  function choose(n) {
    const last = picked;
    if (n && !last) before = scrollY;
    picked = n;
    show();
    if (innerWidth > 860 && n) return card.scrollIntoView({ block: "nearest" });
    if (innerWidth > 860) return;
    scrollTo(0, n ? frame.offsetTop : before);
    (n ? card.querySelector("h2") : rows.get(last))?.focus({ preventScroll: true });
  }

  function show() {
    const folder = folders.find(f => f.n === picked);
    for (const [n, row] of rows) row.setAttribute("aria-pressed", n === picked);
    frame.classList.toggle("open", !!folder);
    card.classList.toggle("empty", !folder);
    card.replaceChildren(...folder ? pathCard(folder, () => choose(null)) : [make("p", "dim", t("path.pick"))]);
  }

  const draw = whenChanged(data => {
    headline.textContent = data.headline;
    summary.textContent = data.summary;
    hiding.textContent = data.hiding;
    hiding.hidden = !data.hiding;
    problems.replaceChildren(...data.problems.map(p => make("li", p.level === "info" ? "l-unknown" : "l-" + p.level,
      null, make("h2", "", p.title), make("p", "", p.detail),
      p.folder >= 0 && button("plain", t("path.number", { n: p.folder + 1 }), () => choose(p.folder + 1)))));
    problems.hidden = !data.problems.length;
    folders = data.folders;
    if (picked && !folders.some(f => f.n === picked)) picked = null;
    rows.clear();
    left.replaceChildren(...folders.map(f => {
      const row = button(f.level && f.level !== "info" ? "warned" : "", null, () => choose(f.n));
      row.append(make("span", "name", `${f.n}. ${f.name}`), make("span", "value", ""),
        make("small", "path-place", f.folder));
      rows.set(f.n, row);
      return make("li", "", null, row);
    }));
    how.replaceChildren(...data.how.map(line => make("li", "", line)));
    show();
  });
  return data => { draw(data); return 30000; };
}

function pathCard(f, close) {
  const name = make("h2", "", f.name);
  name.tabIndex = -1;
  return [
    button("back", "← " + t("ui.back"), close),
    make("div", "", null, name, make("p", "category", `${t("path.number", { n: f.n })} · ${f.from}`)),
    make("p", "path-place", f.folder),
    f.raw && make("p", "dim", t("path.raw", { raw: f.raw })),
    ...f.notes.map(n => make("p", f.level && f.level !== "info" ? "alert" : "", n)),
    f.what && make("p", "what", f.what),
    make("p", "", f.programs ? t("path.programs.some", { n: f.programs, examples: f.examples.join(", ") })
      : t("path.programs.none")),
    ...f.hidden_by.map(h => make("p", "", h)),
    ...f.hides.map(h => make("details", "", null, make("summary", "", h.text),
      make("p", "path-commands", h.commands.join(", ") + (h.count > h.commands.length ? ", …" : "")))),
  ].filter(Boolean);
}
