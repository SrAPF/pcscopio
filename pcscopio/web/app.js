"use strict";

// The key arrives after "#" (key.language) and is kept so that reloading the page still works.
const [newKey, requestedLang] = location.hash.slice(1).split(".");
const key = newKey || sessionStorage.getItem("key") || "";
sessionStorage.setItem("key", key);
if (requestedLang) localStorage.setItem("lang", requestedLang);
history.replaceState(null, "", location.pathname);

// The menu: a few groups on top, and the screens of the open group below them. Screens not built yet are skipped.
// (The groups come from screens.py, so the page and the console list them the same way.)
const GROUPS = JSON.parse(document.querySelector("meta[name=groups]").content);
const groupOf = v => Object.keys(GROUPS).find(g => GROUPS[g].includes(v));
// The views of the newer screens live in their own files, named like the screen: slowView in slow.js, and so on.
const VIEWS = { status: statusView, programs: programsView, disk: diskView, network: networkView, internet: internetView };
for (const v of Object.values(GROUPS).flat()) {
  if (!VIEWS[v] && typeof window[v + "View"] === "function") VIEWS[v] = window[v + "View"];
}
// These wait for the person instead of refreshing on their own.
const ON_REQUEST = ["internet", ...document.querySelector("meta[name=on-request]").content.split(" ")];
const STEPS = ["computer", "router", "exit", "dns", "web"];
const BACKGROUND = ["system", "security", "hardware"];
const $ = id => document.getElementById(id);
const page = $("page");

let lang = localStorage.getItem("lang") || "en";
let texts = {};
let view = "status";
const lastIn = {};         // the last screen seen in each group, to go back to it
let update = null;       // function that refreshes the open view with new data
let timer = 0;
let turn = 0;            // discards replies that arrive after switching views
let chosen = null;       // program open in "What is it doing?"
let parts = [];          // folder open in "What takes up space?"

const t = (id, values = {}) => (texts[id] || id).replace(/\{(\w+)\}/g, (_, k) => values[k]);

/** Creates an element. Text always goes in as text, never as HTML. */
function make(tag, className, text, ...children) {
  const e = document.createElement(tag);
  if (className) e.className = className;
  if (text != null) e.textContent = text;
  e.append(...children.filter(Boolean));
  return e;
}

function button(className, text, action) {
  const b = make("button", className, text);
  b.type = "button";
  b.onclick = action;
  return b;
}

async function ask(path, query = [], options = {}) {
  const r = await fetch(`/api/${path}?${new URLSearchParams([["lang", lang], ...query])}`, { ...options, headers: { "X-PCscopio": key } });
  if (!r.ok) throw new Error(r.status);
  return r;
}
const post = (path, query) => ask(path, query, { method: "POST" });

/** Calls "draw" only when the data has changed, so nothing open gets closed. */
function whenChanged(draw) {
  let before;
  return data => {
    const now = JSON.stringify(data);
    if (now !== before) draw(data);
    before = now;
  };
}

// ---------- frame ----------

async function loadTexts() {
  texts = await (await ask("texts")).json();
  document.documentElement.lang = lang;
  document.querySelectorAll("[data-t]").forEach(e => { e.textContent = t(e.dataset.t); });
  document.querySelectorAll("[data-title]").forEach(e => { e.title = t(e.dataset.title); e.setAttribute("aria-label", e.title); });
  $("nav").setAttribute("aria-label", t("ui.nav"));
  const go = v => { chosen = null; parts = []; open(v); };
  const groups = Object.entries(GROUPS).map(([g, views]) => [g, views.filter(v => VIEWS[v])]).filter(([, v]) => v.length);
  $("nav").replaceChildren(
    make("div", "groups", null, ...groups.map(([g, views]) => {
      const b = button("", t("ui.group." + g), () => go(lastIn[g] || views[0]));
      Object.assign(b.dataset, { group: g, views: views.join(" ") });
      return b;
    })),
    make("div", "views", null, ...groups.flatMap(([g, views]) => views.map(v => {
      const b = button("", t("ui.tab." + v), () => go(v));
      Object.assign(b.dataset, { group: g, view: v });
      return b;
    }))));
  makeFind(groups, go);
}

// ---------- find a screen ----------

// Without capitals or accents, so "bateria" finds "Batería".
const plain = s => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();

function makeFind(groups, go) {
  const input = make("input"), list = make("ul", "find-list");
  Object.assign(input, { type: "search", placeholder: t("ui.search"), autocomplete: "off", spellcheck: false });
  input.setAttribute("aria-label", t("ui.search"));
  input.setAttribute("role", "combobox");
  input.setAttribute("aria-controls", list.id = "find-list");
  input.setAttribute("aria-expanded", "false");
  list.setAttribute("role", "listbox");
  list.hidden = true;
  // Each screen is found by its name, its group or the sentence that says what it answers.
  const screens = groups.flatMap(([g, views]) => views.map(v => ({
    view: v, name: t("ui.tab." + v), group: t("ui.group." + g), about: t("ui.about." + v),
  }))).map(s => ({ ...s, words: plain(`${s.name} ${s.group} ${s.about}`), title: plain(s.name) }));
  let found = [], at = 0;

  const close = () => { list.hidden = true; input.setAttribute("aria-expanded", "false"); };
  const choose = s => { input.value = ""; close(); input.blur(); go(s.view); };
  const mark = () => list.querySelectorAll("[role=option]").forEach((o, i) => {
    o.setAttribute("aria-selected", String(i === at));
    if (i === at) input.setAttribute("aria-activedescendant", o.id);
  });
  const show = () => {
    const words = plain(input.value).split(/\s+/).filter(Boolean);
    if (!words.length) return close();
    found = screens.filter(s => words.every(w => s.words.includes(w)))
      .sort((a, b) => b.title.includes(words[0]) - a.title.includes(words[0])).slice(0, 8);
    at = 0;
    list.replaceChildren(...(found.length ? found.map((s, i) => {
      const o = make("li", "", null, make("strong", "", s.name), make("span", "", s.group), make("small", "", s.about));
      Object.assign(o, { id: "find-" + i, onclick: () => choose(s) });
      o.setAttribute("role", "option");
      o.onmousedown = e => e.preventDefault();  // keep the box open until the click lands
      return o;
    }) : [make("li", "find-none", t("ui.search.none"))]));
    list.hidden = false;
    input.setAttribute("aria-expanded", "true");
    mark();
  };
  input.oninput = show;
  input.onfocus = show;
  input.onblur = close;
  input.onkeydown = e => {
    if (e.key === "Escape") { input.value = ""; close(); }
    else if (e.key === "Enter" && found[at] && !list.hidden) choose(found[at]);
    else if ((e.key === "ArrowDown" || e.key === "ArrowUp") && found.length && !list.hidden) {
      at = (at + (e.key === "ArrowDown" ? 1 : found.length - 1)) % found.length;
      mark();
    } else return;
    e.preventDefault();
  };
  $("find").replaceChildren(input, list);
}

function open(next) {
  view = next;
  turn++;
  clearTimeout(timer);
  const group = groupOf(view);
  lastIn[group] = view;
  for (const b of $("nav").querySelectorAll("button")) {
    const current = b.dataset.view ? b.dataset.view === view : b.dataset.group === group;
    if (current) b.setAttribute("aria-current", b.dataset.view ? "page" : "true"); else b.removeAttribute("aria-current");
    if (b.dataset.view) b.hidden = b.dataset.group !== group;
  }
  $("failed").hidden = true;
  update = null;
  if (ON_REQUEST.includes(view)) return VIEWS[view]();
  page.replaceChildren(make("p", "dim", t("ui.loading")));
  refresh();
}

async function refresh() {
  const mine = turn;
  let wait = 3000;
  clearTimeout(timer);
  if (!document.hidden) {
    const asked = parts;
    try {
      const data = await (await ask(view, asked.map(p => ["p", p]))).json();
      if (mine !== turn || asked !== parts) return;
      if (!update) {
        page.replaceChildren();
        update = VIEWS[view]();
      }
      wait = update(data) || wait;
      $("failed").hidden = true;
    } catch (error) {
      if (mine !== turn) return;
      console.error(error);
      $("failed").hidden = false;
    }
  }
  clearTimeout(timer);
  timer = setTimeout(refresh, wait);
}
document.addEventListener("visibilitychange", () => { if (!document.hidden && update) refresh(); });

// ---------- the lens ----------

function svg(tag, attributes = {}) {
  const e = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attributes)) e.setAttribute(k, v);
  return e;
}

/** Places circles without overlaps: each one as close to the centre as it fits. */
function pack(radii) {
  const placed = [];
  for (const r of radii) {
    let spot = placed.length ? null : { x: 0, y: 0, r };
    for (let d = 0; !spot; d += 2) {
      const turns = Math.max(8, Math.ceil(d / 3));
      for (let i = 0; i < turns && !spot; i++) {
        const a = i / turns * 2 * Math.PI + placed.length;
        const x = Math.cos(a) * d, y = Math.sin(a) * d;
        if (placed.every(p => Math.hypot(p.x - x, p.y - y) >= p.r + r + 3)) spot = { x, y, r };
      }
    }
    placed.push(spot);
  }
  return placed;
}

/** A dish of cells. Each item: { id, name, weight, text, color, action }. */
function makeLens(box) {
  const R = 250, drawing = svg("svg", { viewBox: "-260 -260 520 520" });
  drawing.append(svg("circle", { class: "rim", r: R }));
  box.append(drawing);
  const cells = new Map();
  let before = new Map();
  return items => {
    const shown = items.slice(0, 32);
    for (const p of shown) if (cells.has(p.id)) cells.get(p.id).action = p.action;
    // They only move when something has really changed; otherwise they would never sit still.
    const slack = shown.length ? shown[0].weight * 0.005 : 0;
    const same = shown.length === before.size && shown.every(p =>
      before.has(p.id) && Math.abs(p.weight - before.get(p.id)) <= before.get(p.id) * 0.15 + slack);
    if (same) return;
    before = new Map(shown.map(p => [p.id, p.weight]));
    const largest = Math.max(...shown.map(p => p.weight), 1);
    const placed = pack(shown.map(p => Math.max(Math.sqrt(p.weight / largest) * 100, 9)));
    const reach = Math.max(...placed.map(p => Math.hypot(p.x, p.y) + p.r), 1);
    const scale = Math.min((R - 14) / reach, 1.9);
    shown.forEach((p, i) => {
      let g = cells.get(p.id);
      if (!g) {
        g = svg("g");
        g.append(svg("circle"), svg("circle", { class: "nucleus" }), svg("text"), svg("text", { class: "weight", y: 19 }), svg("title"));
        g.addEventListener("click", () => g.action && g.action());
        g.addEventListener("keydown", e => {
          if (g.action && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); g.action(); }
        });
        cells.set(p.id, g);
      }
      drawing.append(g);
      g.action = p.action;
      const r = placed[i].r * scale, [body, nucleus, name, weight, title] = g.children;
      g.setAttribute("class", `cell c-${p.color}` + (p.action ? "" : " still"));
      g.setAttribute("role", p.action ? "button" : "img");
      if (p.action) g.setAttribute("tabindex", 0);
      g.setAttribute("aria-label", `${p.name}, ${p.text}`);
      g.style.transform = `translate(${placed[i].x * scale}px, ${placed[i].y * scale}px)`;
      title.textContent = `${p.name}: ${p.text}`;
      // The name is written only if it fits whole; for the rest there is the tooltip.
      const fits = p.name.length * 8.6 < r * 1.8 && r > 30;
      body.setAttribute("r", r);
      nucleus.setAttribute("r", fits ? 0 : r * 0.36);
      name.textContent = fits ? p.name : "";
      weight.textContent = fits ? p.text : "";
    });
    for (const [id, g] of cells) if (!before.has(id)) { g.remove(); cells.delete(id); }
  };
}

function legend(text, prefix, colors) {
  return make("div", "legend", null, make("p", "", t(text)), ...colors.map(c => make("span", "c-" + c, t(prefix + c))));
}

// ---------- how is it doing? ----------

function statusView() {
  const headline = make("h1"), sentences = make("ul", "sentences"), lens = make("div", "lens");
  page.append(make("div", "status", null, make("section", "", null, headline, sentences),
    make("section", "", null, lens, legend("ui.lens", "ui.lens.", ["yours", "system", "unknown"]))));
  const draw = makeLens(lens);
  return data => {
    headline.textContent = data.headline;
    sentences.replaceChildren(...data.sentences.map(s => make("li", "l-" + s.level, null,
      make("h2", "", s.title), make("p", "", s.detail), s.tip && make("p", "tip", s.tip))));
    draw(data.programs.map(p => ({
      id: p.id, name: p.name, weight: p.memory, text: p.memory_text,
      color: !p.known ? "unknown" : BACKGROUND.includes(p.category) ? "system" : "yours",
      action: () => { chosen = p.id; open("programs"); },
    })));
  };
}

// ---------- what is it doing? ----------

function programsView() {
  let data = [], drawn = "";
  const search = make("input"), sort = make("select", "", null, ...["memory", "cpu"].map(o => new Option(t("ui.sort." + o), o)));
  search.type = "search";
  search.placeholder = t("ui.search");
  search.setAttribute("aria-label", t("ui.search"));
  sort.setAttribute("aria-label", t("ui.sort"));
  const list = make("ul", "list"), nothing = make("p", "dim", t("ui.no_results")), card = make("section", "card");
  const frame = make("div", "programs", null,
    make("div", "left", null, make("div", "filters", null, search, sort), list, nothing), card);
  page.append(frame);
  const rows = new Map();

  function choose(id) { chosen = id; show(); if (innerWidth <= 860) scrollTo(0, 0); }

  function show() {
    const text = search.value.trim().toLowerCase();
    const shown = data.filter(p => (p.name + " " + p.executables.join(" ")).toLowerCase().includes(text));
    shown.sort((a, b) => b[sort.value] - a[sort.value]);
    const next = shown.map(p => {
      if (!rows.has(p.id)) {
        const b = button("", null, () => choose(p.id));
        b.append(make("span", "name"), make("span", "value"));
        rows.set(p.id, make("li", "", null, b));
      }
      const b = rows.get(p.id).firstChild;
      b.className = p.warnings.length ? "warned" : "";
      b.setAttribute("aria-pressed", p.id === chosen);
      b.children[0].textContent = p.name;
      b.children[1].textContent = p[sort.value + "_text"];
      return rows.get(p.id);
    });
    // Moving only what changes place keeps the keyboard focus.
    next.forEach((row, i) => { if (list.children[i] !== row) list.insertBefore(row, list.children[i] || null); });
    while (list.children.length > next.length) list.lastChild.remove();
    nothing.hidden = next.length > 0;

    const p = data.find(x => x.id === chosen);
    frame.classList.toggle("open", !!p);
    card.classList.toggle("empty", !p);
    if (!p) {
      card.replaceChildren(make("p", "dim", t("ui.pick")));
      drawn = "";
      return;
    }
    const steady = JSON.stringify({ ...p, memory: 0, cpu: 0, memory_text: 0, cpu_text: 0 });
    if (steady !== drawn) {
      const wasOpen = card.dataset.of === p.id && card.querySelector("details")?.open;
      card.replaceChildren(...programCard(p, () => choose(null)));
      card.dataset.of = p.id;
      card.querySelector("details").open = !!wasOpen;
      drawn = steady;
    }
    const figures = card.querySelectorAll(".figures dd");
    figures[0].textContent = p.memory_text;
    figures[1].textContent = p.cpu_text;
  }
  search.oninput = sort.onchange = show;
  return fresh => { data = fresh; show(); };
}

function programCard(p, close) {
  const figure = (id, value) => make("div", "", null, make("dt", "", t(id)), make("dd", "", value));
  const block = (id, values) => values.length
    ? [make("h3", "", t(id)), make("ul", "", null, ...values.map(v => make("li", "", v)))] : [];
  return [
    button("back", "← " + t("ui.back"), close),
    make("div", "", null, make("h2", "", p.name), p.known && make("p", "category", p.category_text)),
    ...p.warnings.map(w => make("p", "alert", w)),
    make("p", "what", p.what),
    ...p.notes.map(n => make("p", "", n)),
    make("dl", "figures", null, figure("ui.memory", p.memory_text), figure("ui.cpu", p.cpu_text), figure("ui.processes", p.processes)),
    make("div", "", null, make("h3", "", t("ui.if_closed")), make("p", "", p.if_closed)),
    p.opened_by.length && make("div", "", null, make("h3", "", t("ui.opened_by")), make("p", "", p.opened_by.join(", "))),
    make("p", "dim", p.since),
    make("details", "", null, make("summary", "", t("ui.technical")),
      ...block("ui.files", p.executables),
      ...block("ui.location", p.paths.length ? p.paths : [t("ui.hidden_location")]),
      ...block("ui.services", p.services)),
  ].filter(Boolean);
}

// ---------- what takes up space? ----------

function diskView() {
  const choices = make("div", "disks"), intro = make("p", "note", t("ui.disk.intro"));
  const bar = make("progress"), progress = make("p"), working = make("div", "working", null, bar, progress,
    button("plain", t("ui.disk.stop"), () => post("disk/stop").then(refresh)));
  bar.max = 100;
  const notice = make("p", "note"), cleanable = make("section", "cleanable");
  const trail = make("nav", "trail"), card = make("section", "card"), list = make("ul", "list"), lens = make("div", "lens");
  trail.setAttribute("aria-label", t("ui.disk.where"));
  const biggest = make("section", "biggest");
  const explorer = make("div", "explorer", null, make("div", "", null, trail, card, list),
    make("div", "side", null, lens, legend("ui.disk.lens", "ui.disk.lens.", ["yours", "system", "clean", "unknown"])));
  page.append(make("h1", "", t("ui.nav.disk")), intro, choices, working, notice, cleanable, explorer, biggest);
  const draw = makeLens(lens);
  let root = "";

  async function enter(next) {
    parts = next;
    await refresh();
    const top = trail.getBoundingClientRect().top;
    if (top < 0 || top > innerHeight) trail.scrollIntoView();
  }

  const drawChoices = whenChanged(([disks, current]) => choices.replaceChildren(...disks.map(d => {
    const b = button("", null, async () => { parts = []; await post("disk/look", [["disk", d.name]]); refresh(); });
    const meter = make("meter");
    Object.assign(meter, { max: 100, high: 90, optimum: 0, value: d.used });
    b.append(make("strong", "", d.name), meter, make("span", "", d.text));
    b.setAttribute("aria-pressed", d.name === current);
    return b;
  })));

  const drawCleanable = whenChanged(c => cleanable.replaceChildren(make("h2", "", c.title), ...c.list.map(x =>
    make("details", "", null, make("summary", "", null, make("span", "name", x.name), make("span", "value", x.size_text)),
      make("p", "", x.what), make("p", "", x.how)))));

  const drawFolder = whenChanged(f => {
    const steps = [[root, []], ...f.parts.map((p, i) => [p, f.parts.slice(0, i + 1)])];
    trail.replaceChildren(...steps.map(([name, to], i) =>
      i < steps.length - 1 ? button("", name, () => enter(to)) : make("span", "", name)));
    const failed = make("p", "alert", t("ui.disk.cannot_open"));
    failed.hidden = true;
    const label = f.label && f.label !== f.name ? f.label + ", " : "";
    card.replaceChildren(
      make("div", "", null, make("h2", "", f.name), make("p", "category", label + f.size_text)),
      make("p", "", f.what),
      ...(f.can_delete ? [make("div", "", null, make("h3", "", t("ui.disk.can_delete")), make("p", "", f.can_delete))] : []),
      button("plain", t("ui.disk.open"), async () => {
        failed.hidden = (await (await post("disk/open", f.parts.map(p => ["p", p]))).json()).ok;
      }), failed);
  });

  const drawList = whenChanged(children => {
    list.replaceChildren(...children.map(c => {
      const row = c.parts ? button("c-" + c.color, null, () => enter(c.parts)) : make("div", "c-" + c.color);
      row.append(make("span", "name", c.name, c.label && c.label !== c.name && make("small", "", c.label)),
        make("span", "value", c.size_text));
      return make("li", "", null, row);
    }));
    if (!children.length) list.append(make("li", "dim", t("ui.disk.empty")));
    draw(children.map(c => ({ id: c.id, name: c.name, weight: c.size, text: c.size_text, color: c.color,
      action: c.parts && (() => enter(c.parts)) })));
  });

  const drawBiggest = whenChanged(files => biggest.replaceChildren(make("h2", "", t("ui.disk.biggest")),
    make("ul", "list", null, ...files.map(f => {
      const row = button("", null, () => enter(f.parts));
      row.append(make("span", "name", f.name), make("span", "value", f.size_text), make("small", "", f.folder));
      if (f.what) row.append(make("small", "", f.what));
      return make("li", "", null, row);
    }))));

  return data => {
    const s = data.scan, looking = s?.state === "looking";
    drawChoices([data.disks, s?.disk]);
    intro.hidden = !!s;
    working.hidden = !looking;
    explorer.hidden = !s;
    cleanable.hidden = biggest.hidden = !s || looking;
    notice.textContent = s?.state === "stopped" ? t("ui.disk.stopped") : s?.notice || "";
    notice.hidden = !notice.textContent;
    if (!s) return 3000;
    bar.value = s.progress;
    progress.textContent = t("ui.disk.looking", { files: s.files, size: s.seen });
    root = s.disk;
    parts = s.folder.parts;
    drawFolder(s.folder);
    drawList(s.children);
    if (!looking) { drawCleanable(s.cleanable); drawBiggest(s.biggest); }
    return looking ? 1000 : 10000;
  };
}

// ---------- who is it talking to? ----------

function networkView() {
  const headline = make("h1"), notice = make("p", "note"), note = make("p", "note"), talks = make("ul", "talks");
  page.append(headline, note, notice, talks);
  return whenChanged(data => {
    headline.textContent = data.headline;
    note.textContent = t("ui.network.note", { date: new Date(data.date + "T12:00").toLocaleDateString(lang, { dateStyle: "long" }) });
    notice.textContent = data.notice;
    notice.hidden = !data.notice;
    talks.replaceChildren(...data.programs.map(p => make("li", "talk", null,
      make("div", "", null, make("h2", "", p.name), p.explanation && make("p", "", p.explanation)),
      make("ul", "destinations", null, ...p.destinations.map(d => {
        const row = make("li", "", null,
          make("span", "", d.where ? `${d.who} (${d.where})` : d.who),
          make("span", "count", `${d.count} ${t(d.count === 1 ? "ui.network.connection" : "ui.network.connections")}`),
          make("small", "", d.purpose.join(", ")));
        row.title = d.ips.join("\n");
        return row;
      })))));
  });
}

// ---------- why is my internet down? ----------

function internetView() {
  const mine = turn;
  const start = button("primary", t("ui.internet.start"), check);
  const path = make("ol", "path"), verdict = make("section", "verdict");
  verdict.setAttribute("role", "status");
  path.hidden = verdict.hidden = true;
  page.replaceChildren(make("div", "internet", null, make("h1", "", t("ui.nav.internet")),
    make("p", "note", t("ui.internet.intro")), start, verdict, path, make("p", "note", t("ui.internet.notice"))));

  function record(s, i) {
    if (s.verdict) {
      verdict.replaceChildren(make("h2", "", s.title), make("p", "", s.detail));
      verdict.hidden = false;
      return;
    }
    const li = path.children[i];
    li.className = "done l-" + (s.ok ? "ok" : s.ok === false ? "critical" : "warning");
    li.lastChild.textContent = s.text;
    if (path.children[i + 1]) path.children[i + 1].className = "now";
  }

  async function check() {
    start.disabled = true;
    start.textContent = t("ui.internet.checking");
    $("failed").hidden = true;
    path.hidden = false;
    verdict.hidden = true;
    path.replaceChildren(...STEPS.map((s, i) => make("li", i ? "" : "now", null, make("h3", "", t("step." + s)), make("p"))));
    try {
      const reader = (await post("internet")).body.getReader(), decoder = new TextDecoder();
      let rest = "", i = 0;
      for (;;) {
        const { done, value } = await reader.read();
        if (done) break;
        const lines = (rest + decoder.decode(value, { stream: true })).split("\n");
        rest = lines.pop();
        for (const line of lines) record(JSON.parse(line), i++);
      }
    } catch (error) {
      console.error(error);
      path.hidden = true;
      if (mine === turn) $("failed").hidden = false;
    }
    start.disabled = false;
    start.textContent = t("ui.internet.again");
  }
}

// ---------- buttons at the top ----------

$("language").onclick = async () => {
  lang = lang === "en" ? "es" : "en";
  localStorage.setItem("lang", lang);
  await loadTexts();
  open(view);
};
$("theme").onclick = () => {
  const theme = document.documentElement.dataset.theme === "light" ? "dark" : "light";
  document.documentElement.dataset.theme = theme;
  localStorage.setItem("theme", theme);
};
$("quit").onclick = async () => {
  turn++;
  clearTimeout(timer);
  update = null;
  await post("quit").catch(() => {});
  document.querySelector(".buttons").hidden = $("nav").hidden = $("failed").hidden = true;
  page.replaceChildren(make("h1", "", t("ui.closed")), make("p", "note", t("ui.closed.detail")));
};

document.documentElement.dataset.theme = localStorage.getItem("theme") || "dark";
loadTexts().then(() => open("status")).catch(() => {
  // Without a valid key there are no texts to ask for, so this message is written here.
  $("nav").hidden = document.querySelector(".buttons").hidden = true;
  page.replaceChildren(make("h1", "", "This address is no longer valid"),
    make("p", "note", "Open PCscopio again, or use the address shown in its window."),
    make("p", "note", "Esta dirección ya no vale. Abre PCscopio otra vez, o usa la que aparece en su ventana."));
});
