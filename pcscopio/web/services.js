"use strict";

/** What are all these services? What stands out first, then a list by origin and a card for the chosen one. */
function servicesView() {
  const headline = make("h1"), summary = make("p", "note"), findings = make("ul", "sentences services-findings");
  const left = make("div", "left"), card = make("section", "card");
  const frame = make("div", "programs services", null, left, card), notes = make("div");
  page.append(headline, summary, findings, frame, notes);
  const rows = new Map(), folded = new Set(["system"]);
  let items = [], picked = null, before = 0;

  function choose(id) {
    const last = picked;
    if (id && !last) before = scrollY;
    picked = id;
    show();
    if (innerWidth > 860) return card.scrollIntoView({ block: "nearest" });
    scrollTo(0, id ? frame.offsetTop : before);
    (id ? card.querySelector("h2") : rows.get(last))?.focus({ preventScroll: true });
  }

  function show() {
    const s = items.find(x => x.name === picked);
    for (const [id, row] of rows) row.setAttribute("aria-pressed", id === picked);
    frame.classList.toggle("open", !!s);
    card.classList.toggle("empty", !s);
    card.replaceChildren(...s ? servicesCard(s, () => choose(null)) : [make("p", "dim", t("services.pick"))]);
  }

  const draw = whenChanged(data => {
    headline.textContent = data.headline;
    summary.textContent = data.summary;
    summary.hidden = !data.summary;
    findings.replaceChildren(...data.findings.map(f => make("li", "l-" + f.level, null,
      make("h2", "", f.title), make("p", "", f.text),
      make("div", "services-names", null, ...f.ids.map((id, i) => button("plain", f.names[i], () => choose(id)))),
      f.link && VIEWS[f.link] && make("div", "services-names", null,
        button("plain", t("services.events"), () => open(f.link))))));
    findings.hidden = !data.findings.length;
    items = data.groups.flatMap(g => g.items);
    rows.clear();
    left.replaceChildren(...data.groups.map(g => {
      const list = make("ul", "list", null, ...g.items.map(s => {
        const row = button(s.level === "warning" ? "warned" : "", null, () => choose(s.name));
        row.append(make("span", "name", s.title), make("span", "value", t("services.state." + s.state)));
        rows.set(s.name, row);
        return make("li", "", null, row);
      }));
      const box = make("details", "services-group", null, make("summary", "", g.title), make("p", "dim", g.intro),
        list);
      box.open = !folded.has(g.id) || g.items.some(s => s.name === picked);
      box.addEventListener("toggle", () => box.open ? folded.delete(g.id) : folded.add(g.id));
      return box;
    }));
    frame.hidden = !items.length;
    notes.replaceChildren(...data.notes.map(n => make("p", "note", n)));
    show();
  });
  return data => { draw(data); return 120000; };
}

function servicesCard(s, close) {
  const name = make("h2", "", s.title);
  name.tabIndex = -1;
  return [
    button("back", "← " + t("ui.back"), close),
    make("div", "", null, name, make("p", "category", s.status)),
    ...s.problems.map(p => make("p", "alert", p)),
    ...s.lines.map((line, i) => make("p", i ? "" : "what", line)),
    s.verdict_text && make("div", "", null, make("h3", "", t("services.need")), make("p", "", s.verdict_text),
      s.warn && make("p", "", s.warn)),
    s.how && make("div", "", null, make("h3", "", t("services.how_title")), make("p", "", s.how)),
    s.link && VIEWS[s.link] && button("plain", t("services.open", { screen: t("ui.tab." + s.link) }),
      () => open(s.link)),
    make("details", "", null, make("summary", "", t("services.technical")),
      make("ul", "", null, ...[t("services.name", { name: s.name }), s.program && t("services.program", s),
        s.company && t("services.made", s)].filter(Boolean).map(x => make("li", "", x)))),
  ].filter(Boolean);
}
