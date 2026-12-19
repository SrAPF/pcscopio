"use strict";

/** Virtual machines: which there are, how much disk each takes, what was left behind and how to make them smaller. */
function virtualView() {
  const headline = make("h1"), problems = make("ul", "sentences");
  const machines = make("section", "cleanable virtual-list"), loose = make("section", "cleanable virtual-list");
  const notes = make("div");
  const where = make("ul");
  page.append(headline, make("p", "note", t("virtual.intro")), problems, machines, loose, notes,
    make("details", "virtual-where", null, make("summary", "", t("virtual.where")), where));

  const draw = whenChanged(data => {
    headline.textContent = data.headline;
    problems.replaceChildren(...data.problems.map(p => make("li", p.level === "info" ? "l-unknown" : "l-warning", null,
      make("h2", "", p.title), make("p", "", p.detail))));
    problems.hidden = !data.problems.length;
    machines.replaceChildren(make("h2", "", t("virtual.machines_title")), ...data.machines.map(m => virtualMachine(m)));
    machines.hidden = !data.machines.length;
    loose.replaceChildren(make("h2", "", t("virtual.loose_title")), ...data.loose.map(d => make("details", "", null,
      make("summary", "", null, make("span", "name virtual-path", d.path), make("span", "value", d.size_text)),
      make("p", "", d.text), virtualOpen(d.folder))));
    loose.hidden = !data.loose.length;
    notes.replaceChildren(...data.notes.map(n => make("p", "note", n)));
    where.replaceChildren(...data.places.map(p => make("li", "", p)));
  });
  return data => { draw(data); return 120000; };
}

function virtualMachine(m) {
  return make("details", "", null,
    make("summary", "", null, make("span", "name", m.name), make("span", "value", m.size_text)),
    make("p", "dim", m.kind),
    m.folder && make("p", "virtual-path", t("virtual.place", { path: m.folder })),
    m.config && make("p", "virtual-path", t("virtual.config", { path: m.config })),
    m.disks.length && make("h3", "", t("virtual.disks_title")),
    m.disks.length && make("ul", "virtual-disks", null, ...m.disks.map(d => make("li", "", null,
      make("span", "value", d.size_text), make("span", "virtual-path", d.path)))),
    ...m.lines.map(line => make("p", "", line)),
    make("h3", "", t("virtual.how_title")),
    make("p", "", m.how),
    m.folder && virtualOpen(m.folder));
}

/** A button that shows the folder in the file explorer. */
function virtualOpen(folder) {
  const failed = make("p", "alert", t("virtual.cannot_open"));
  failed.hidden = true;
  const open = button("plain", t("virtual.open"), async () => {
    let ok = false;
    try {
      ok = (await (await post("virtual/open", [["folder", folder]])).json()).ok;
    } catch (error) {
      console.error(error);
    }
    failed.hidden = ok;
  });
  return make("p", "", null, open, failed);
}
