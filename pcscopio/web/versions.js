"use strict";

/** Which versions do I have? What to look at first, then the tools and a card with every copy of the chosen one. */
function versionsView() {
  const headline = make("h1"), intro = make("p", "note", t("versions.intro")), findings = make("ul", "sentences versions-findings");
  const left = make("ul", "list"), card = make("section", "card");
  const frame = make("div", "programs versions-tools", null, left, card);
  const notes = make("div", "versions-notes");
  page.append(headline, intro, findings, frame, notes);
  const rows = new Map();
  let tools = [], picked = null, before = 0;

  function choose(id) {
    const last = picked;
    if (id && !last) before = scrollY;
    picked = id;
    show();
    if (innerWidth > 860) return;
    scrollTo(0, id ? frame.offsetTop : before);
    (id ? card.querySelector("h2") : rows.get(last))?.focus({ preventScroll: true });
  }

  function show() {
    const tool = tools.find(x => x.id === picked);
    for (const [id, row] of rows) row.setAttribute("aria-pressed", id === picked);
    frame.classList.toggle("open", !!tool);
    card.classList.toggle("empty", !tool);
    card.replaceChildren(...tool ? versionsCard(tool, () => choose(null)) : [make("p", "dim", t("versions.pick"))]);
  }

  const draw = whenChanged(data => {
    headline.textContent = data.headline;
    findings.replaceChildren(...data.findings.map(f => make("li", f.level === "info" ? "l-unknown" : "l-" + f.level,
      null, make("h2", "", f.title), make("p", "", f.detail))));
    findings.hidden = !data.findings.length;
    tools = data.tools;
    if (picked && !tools.some(x => x.id === picked)) picked = null;
    rows.clear();
    left.replaceChildren(...tools.map(tool => {
      const row = button(tool.warned ? "warned" : "", null, () => choose(tool.id));
      row.append(make("span", "name", tool.name), make("span", "value", tool.value));
      rows.set(tool.id, row);
      return make("li", "", null, row);
    }));
    frame.hidden = !tools.length;
    notes.replaceChildren(...data.notes.map(n => make("p", "note", n)));
    show();
  });
  return data => { draw(data); return 60000; };
}

function versionsCard(tool, close) {
  const name = make("h2", "", tool.name);
  name.tabIndex = -1;
  const commands = tool.commands.length && make("div", "", null, make("h3", "", t("versions.typing")),
    make("dl", "versions-typing", null, ...tool.commands.map(c => make("div", c.store ? "versions-store" : "", null,
      make("dt", "", null, make("code", "", c.command)), make("dd", "", c.opens)))));
  const copies = make("div", "", null, make("h3", "", t("versions.found")),
    make("ul", "versions-copies", null, ...tool.copies.map(c => make("li",
      c.ended || c.where === "stub" ? "versions-old" : "", null,
      make("strong", "", c.name),
      c.uses.length && make("span", "versions-uses", `${t("versions.opens")}: ${c.uses.join(", ")}`),
      c.path && make("small", "", c.path),
      ...c.notes.map(n => make("p", "", n))))));
  return [
    button("back", "← " + t("ui.back"), close),
    make("div", "", null, name, tool.summary && make("p", "category", tool.summary)),
    make("p", "what", tool.what),
    commands,
    copies,
  ].filter(Boolean);
}
