"use strict";

let litPiece = null; // piece of memory being explained; kept when coming back to the view

function memoryView() {
  const CHIPS = 8, PER_CHIP = 48;
  const headline = make("h1"), note = make("p", "note"), scale = make("p", "scale");
  const stick = make("div", "stick"), squares = [];
  for (let i = 0; i < CHIPS; i++) {
    const chip = make("div", "chip");
    for (let j = 0; j < PER_CHIP; j++) squares.push(chip.appendChild(make("i")));
    stick.append(chip);
  }
  stick.setAttribute("aria-hidden", "true"); // the list below says the same in words
  const list = make("ul", "list pieces"), card = make("section", "card"), facts = make("ul", "sentences");
  const questions = make("section", "cleanable");
  page.append(headline, note, stick, scale,
    make("div", "filling", null, make("section", "", null, make("h2", "", t("memory.pieces")), list), card), facts, questions);

  const rows = new Map();
  let pieces = [], hovered = null, drawn = "";
  const exists = id => pieces.some(p => p.id === id);

  function show() {
    const id = exists(hovered) ? hovered : litPiece;
    stick.classList.toggle("lit", exists(hovered));
    for (const s of squares) s.classList.toggle("on", s.dataset.of === id);
    for (const [key, row] of rows) {
      row.firstChild.setAttribute("aria-pressed", key === litPiece);
      row.firstChild.classList.toggle("on", key === id);
    }
    const p = pieces.find(x => x.id === id);
    const steady = JSON.stringify([p.id, p.name, p.what, p.verdict]);
    if (steady !== drawn) {
      card.replaceChildren(...[
        make("div", "", null, make("h2", "", p.name), make("p", "category")),
        make("p", "what", p.what),
        make("div", "", null, make("h3", "", t("memory.verdict")), make("p", "", p.verdict)),
        p.program && button("plain", t("memory.open"), () => { chosen = p.program; open("programs"); }),
      ].filter(Boolean));
      drawn = steady;
    }
    card.querySelector(".category").textContent = `${p.size_text}, ${p.percent_text}`;
  }

  const choose = id => { litPiece = id; show(); };
  const hover = id => { if (id !== hovered) { hovered = id; show(); } };
  const under = e => e.target.closest("[data-of]")?.dataset.of || null;
  for (const area of [stick, list]) {
    area.onpointerover = e => { if (e.pointerType === "mouse") hover(under(e)); };
    area.onpointerleave = () => hover(null);
    area.onclick = e => { if (under(e)) choose(under(e)); };
  }

  function drawPieces() {
    const next = pieces.map(p => {
      if (!rows.has(p.id)) {
        const b = button("", null, null);
        b.append(make("span", "name"), make("span", "value"));
        b.onfocus = () => { if (b.matches(":focus-visible")) choose(p.id); };
        rows.set(p.id, make("li", "", null, b));
        rows.get(p.id).dataset.of = p.id;
      }
      const row = rows.get(p.id);
      row.className = "m-" + p.color;
      row.firstChild.children[0].textContent = p.name;
      row.firstChild.children[1].textContent = `${p.size_text} · ${p.percent_text}`;
      return row;
    });
    // Moving only what changes place keeps the keyboard focus.
    next.forEach((row, i) => { if (list.children[i] !== row) list.insertBefore(row, list.children[i] || null); });
    while (list.children.length > next.length) list.lastChild.remove();
    for (const id of rows.keys()) if (!exists(id)) rows.delete(id);

    let i = 0;
    for (const p of pieces) {
      for (let n = 0; n < p.squares && i < squares.length; n++, i++) {
        if (squares[i].dataset.of === p.id && squares[i].dataset.color === p.color) continue;
        squares[i].dataset.of = p.id;
        squares[i].dataset.color = p.color;
        squares[i].className = "m-" + p.color;
      }
    }
  }

  const drawFacts = whenChanged(s => facts.replaceChildren(...(s ? [make("li", "l-" + s.level, null,
    make("h2", "", s.title), make("p", "", s.detail), make("p", "", s.what))] : [])));
  const drawQuestions = whenChanged(all => questions.replaceChildren(make("h2", "", t("memory.questions")),
    ...all.map(q => make("details", "", null, make("summary", "", null, make("span", "name", q.title)), make("p", "", q.text)))));

  return data => {
    headline.textContent = data.headline;
    note.textContent = data.note;
    scale.textContent = data.square;
    pieces = data.pieces;
    if (!exists(litPiece)) litPiece = pieces[0].id;
    drawPieces();
    show();
    drawFacts(data.swap);
    drawQuestions(data.questions);
    return 4000;
  };
}
