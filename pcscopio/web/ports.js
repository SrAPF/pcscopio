"use strict";

/** Who is using this port? A list that can be filtered by number or name, and a card for the chosen port. */
function portsView() {
  const headline = make("h1"), summary = make("p", "note"), search = make("input"), found = make("p", "ports-found");
  search.type = "search";
  search.inputMode = "search";
  search.placeholder = t("ports.filter");
  search.setAttribute("aria-label", t("ports.filter"));
  found.setAttribute("role", "status");
  const lists = make("div"), left = make("div", "left", null, make("div", "filters", null, search), found, lists);
  const card = make("section", "card"), frame = make("div", "programs ports", null, left, card);
  const notes = make("div");
  page.append(headline, summary, frame, notes);
  let data = { waiting: [], talking: [] }, picked = null, before = 0;

  function choose(id) {
    const last = picked;
    if (id && !last) before = scrollY;
    picked = id;
    show();
    // On a phone the card takes the place of the list: going back returns to the same row.
    if (innerWidth > 860) return;
    scrollTo(0, id ? 0 : before);
    (id ? card.querySelector("h2") : lists.querySelector(`[data-id="${CSS.escape(last || "")}"]`))
      ?.focus({ preventScroll: true });
  }

  function matches(r, text) {
    if (!text) return true;
    if (/^\d+$/.test(text)) return r.port === +text || r.remote_port === +text;
    return (r.name + " " + r.meaning).toLowerCase().includes(text.toLowerCase());
  }

  function show() {
    const text = search.value.trim();
    const focused = document.activeElement?.dataset?.id;
    const section = (title, rows) => rows.length && make("section", "", null, make("h2", "", title),
      make("ul", "list", null, ...rows.map(r => {
        const row = button("", null, () => choose(r.id));
        row.dataset.id = r.id;
        row.setAttribute("aria-pressed", r.id === picked);
        row.append(make("span", "name", `${r.port} ${r.protocol} · ${r.name}`),
          make("small", "", r.kind === "talking" ? r.where : r.meaning || r.where));
        return make("li", "", null, row);
      })));
    const waiting = data.waiting.filter(r => matches(r, text)), talking = data.talking.filter(r => matches(r, text));
    lists.replaceChildren(...[section(t("ports.waiting"), waiting), section(t("ports.talking"), talking)]
      .filter(Boolean));
    if (focused) lists.querySelector(`[data-id="${CSS.escape(focused)}"]`)?.focus();
    const number = /^\d+$/.test(text) && +text;
    const listening = waiting.some(r => r.port === number);
    found.textContent = number && number < 65536 && !listening
      ? t(talking.length ? "ports.free_talking" : "ports.free", { port: number })
      : !waiting.length && !talking.length ? t("ports.nothing") : "";
    found.hidden = !found.textContent;

    const r = [...data.waiting, ...data.talking].find(x => x.id === picked);
    frame.classList.toggle("open", !!r);
    card.classList.toggle("empty", !r);
    card.replaceChildren(...r ? portsCard(r, () => choose(null)) : [make("p", "dim", t("ports.pick"))]);
  }

  const draw = whenChanged(fresh => {
    data = fresh;
    headline.textContent = data.headline;
    summary.textContent = data.summary;
    notes.replaceChildren(...[...data.notes, data.finding].map(n => make("p", "note", n)));
    show();
  });
  search.oninput = show;
  return fresh => { draw(fresh); return 10000; };
}

function portsCard(r, close) {
  const block = (title, ...children) => make("div", "", null, make("h3", "", title), ...children);
  const name = make("h2", "", t("remote.port", { port: r.port, protocol: r.protocol }));
  name.tabIndex = -1;
  return [
    button("back", "← " + t("ui.back"), close),
    make("div", "", null, name, make("p", "category", r.name)),
    make("p", "what", r.what),
    r.meaning && block(t("ports.meaning"), make("p", "", r.meaning)),
    block(t("ports.where"), make("p", "", r.where)),
    block(t("ports.how"), make("p", "", r.how)),
    block(t("ports.commands"), ...r.commands.map(c => make("code", "ports-code", c)),
      make("p", "dim", t("ports.commands.note"))),
    r.key && VIEWS.programs && button("plain", t("ports.see_program"), () => { chosen = r.key; open("programs"); }),
    make("details", "", null, make("summary", "", t("ports.technical")),
      make("ul", "", null, ...[...r.addresses, r.pid != null && t("ports.process", { pid: r.pid }), r.path]
        .filter(Boolean).map(x => make("li", "", x)))),
  ].filter(Boolean);
}
