"use strict";

let permissionsText = ""; // what was asked last, so switching language explains it again

async function askPermissions(text) {
  return (await ask("permissions", [], { method: "POST", body: text })).json();
}

function permissionsView() {
  const mine = turn, p = (id, values) => t("permissions." + id, values);
  const box = make("textarea"), answer = make("section", "answer"), board = permissionsBoard(mine);
  let asked = 0;
  box.rows = 3;
  box.spellcheck = false;
  box.value = permissionsText;
  box.setAttribute("aria-label", p("label"));
  answer.setAttribute("role", "status");

  async function explain(text) {
    const number = ++asked;
    box.value = permissionsText = text;
    try {
      const told = await askPermissions(text);
      if (mine !== turn || number !== asked) return;
      $("failed").hidden = true;
      answer.replaceChildren(...permissionsAnswer(told, explain));
      if (told.number) board.set(told.number, told.cards[0].folder);
    } catch (error) {
      if (mine !== turn) return;
      console.error(error);
      $("failed").hidden = false;
    }
  }
  // Enter asks; Shift+Enter writes another line.
  box.onkeydown = e => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); explain(box.value); }
  };
  page.replaceChildren(make("h1", "", p("title")), make("p", "note", p("intro")),
    make("div", "permits", null,
      make("div", "", null, make("label", "asking", p("label"), box), button("primary", p("explain"), () => explain(box.value)),
        make("p", "note", p("only_looks")), answer),
      board.element));
  board.set("755", false);
  explain(permissionsText);
}

/** The answer from the server, already in words. */
function permissionsAnswer(told, explain) {
  const p = id => t("permissions." + id);
  if (told.kind === "empty") {
    return [make("h3", "", p("examples")),
      make("div", "examples", null, ...told.examples.map(e => button("plain", e, () => explain(e))))];
  }
  const fixes = list => list.filter(Boolean).map(f => make("div", "fix", null, make("p", "", f.text), f.command && make("code", "", f.command)));
  const many = told.cards.length > 2;
  return [
    make("h2", "l-" + told.level, told.headline),
    ...told.detail.map(d => make("p", "", d)),
    told.answers.length && make("dl", "rights", null, ...told.answers.map(a => make("div", a.ok == null ? "" : a.ok ? "yes" : "no", null,
      make("dt", "", a.what), make("dd", "", a.text)))),
    ...fixes(told.fixes),
    told.steps.length && make("h3", "", p("steps")),
    told.steps.length && make("ol", "path", null, ...told.steps.map(s => make("li", "done l-" + s.level, null,
      make("h3", "", s.path), make("p", "", s.text)))),
    ...told.cards.map(c => {
      const title = [make("strong", "", c.name || c.type), make("span", "", `${c.number}  ${c.letters}`)];
      const body = [
        (many || c.name) && c.headline !== told.headline && make("p", "", c.headline + "."),
        c.people.length && make("ul", "people", null, ...c.people.map(x => make("li", x.you ? "you" : "", null,
          make("strong", "", x.name ? `${x.who} (${x.name})` : x.who), " ", x.can, x.you && make("small", "", p("you"))))),
        ...c.notes.map(n => make("p", "dim", n)), ...fixes([c.fix])];
      if (!many) return make("div", "permit", null, make("h3", "l-" + c.level, null, ...title), ...body);
      const e = make("details", "permit", null, make("summary", "l-" + c.level, null, ...title), ...body);
      e.open = c.level !== "ok";
      return e;
    }),
  ].filter(Boolean);
}

/** The 3x3 board: each row of switches adds up to one digit of the number. */
function permissionsBoard(mine) {
  const p = id => t("permissions." + id), seen = new Map();
  let mode = 0, folder = false, updates = 0;
  const kinds = ["file", "folder"].map(k => button("plain", p("board." + k), () => { folder = k === "folder"; update(); }));
  const titles = ["read", "change", "run"].map(() => make("span", "title"));
  const rows = ["owner", "group", "others"].map((who, i) => {
    const switches = [4, 2, 1].map(value => {
      const bit = value << (6 - 3 * i), b = button("switch", null, () => { mode ^= bit; update(); });
      b.setAttribute("role", "switch");
      return { b, bit };
    });
    return { who, switches, digit: make("output", "digit"), can: make("p", "dim") };
  });
  const headline = make("p", "found"), letters = make("span", "letters"), command = make("code");
  const element = make("section", "board", null, make("h2", "", p("board")), make("div", "kinds", null, ...kinds),
    make("div", "grid", null, make("span"), ...titles, make("span"),
      ...rows.flatMap(r => [make("strong", "", p("who." + r.who)), ...r.switches.map(s => s.b), r.digit, r.can])),
    headline, make("div", "fix", null, make("p", "", p("board.command")), command, letters), make("p", "note", p("board.note")));
  headline.setAttribute("role", "status");

  async function update() {
    const number = mode.toString(8).padStart(3, "0"), kind = folder ? "folder" : "file", order = ++updates;
    kinds.forEach((b, i) => b.setAttribute("aria-pressed", folder === (i === 1)));
    ["read", "change", "run"].forEach((a, i) => { titles[i].textContent = p(`board.${kind}.${a}`); });
    for (const [i, r] of rows.entries()) {
      r.digit.textContent = mode >> (6 - 3 * i) & 7;
      r.switches.forEach((s, j) => {
        s.b.setAttribute("aria-checked", !!(mode & s.bit));
        s.b.setAttribute("aria-label", `${p("who." + r.who)}: ${titles[j].textContent}`);
      });
    }
    command.textContent = `chmod ${number} ${p("board.name")}`;
    try {
      if (!seen.has(number)) seen.set(number, await askPermissions(number));
      if (mine !== turn || order !== updates) return;
      const card = seen.get(number).cards.find(c => c.folder === folder);
      card.people.forEach((x, i) => { rows[i].can.textContent = x.can; });
      headline.textContent = card.headline + ".";
      headline.className = "found l-" + card.level;
      letters.textContent = card.letters;
    } catch (error) {
      if (mine === turn) $("failed").hidden = false;
    }
  }
  return { element, set(number, isFolder) { mode = parseInt(number, 8); folder = isFolder; update(); } };
}
