"use strict";

// The last answer and a look still running, kept while going to other views and back. Only in memory.
let grownAnswer = null, grownWatch = null, grownSince = 0;
const GROWN_LIMIT = 20;

/** What grew in the last 7 days? On a button: the folders with the most new or changed files. */
function grownView() {
  const mine = turn;
  const headline = make("h1", "", t("grown.question"));
  const start = button("primary", t("grown.start"), search);
  const bar = make("progress"), elapsed = make("p");
  const working = make("div", "working", null, bar, elapsed,
    make("p", "note", t("grown.looking_note", { limit: GROWN_LIMIT })));
  const result = make("section", "grown");
  result.setAttribute("role", "status");
  working.hidden = true;
  page.replaceChildren(headline, make("p", "note", t("grown.intro")), start, working, result);

  function tick() {
    if (mine !== turn || !grownWatch) return;
    const seconds = Math.round((Date.now() - grownSince) / 1000);
    bar.max = GROWN_LIMIT;
    bar.value = Math.min(seconds, GROWN_LIMIT);
    elapsed.textContent = t("grown.looking", { seconds, limit: GROWN_LIMIT });
    setTimeout(tick, 500);
  }

  function search() {
    if (!grownWatch) {
      grownSince = Date.now();
      const asked = lang;
      grownWatch = post("grown").then(r => r.json()).then(data => (grownAnswer = { lang: asked, data }))
        .finally(() => { grownWatch = null; });
    }
    wait();
  }

  async function wait() {
    start.disabled = true;
    working.hidden = false;
    result.replaceChildren();
    $("failed").hidden = true;
    tick();
    try {
      const answer = await grownWatch;
      if (mine === turn) show(answer);
    } catch (error) {
      console.error(error);
      if (mine === turn) $("failed").hidden = false;
    }
    if (mine !== turn) return;
    start.disabled = false;
    working.hidden = true;
  }

  function show(answer) {
    if (answer) start.textContent = t("grown.again");
    // Words come from the server, so an answer in the other language waits for the next look.
    if (!answer || answer.lang !== lang) return;
    headline.textContent = answer.data.headline;
    result.replaceChildren(...grownResult(answer.data));
  }

  if (grownWatch) wait(); else show(grownAnswer);
}

function grownResult(data) {
  return [
    make("p", "", data.summary),
    data.stopped && make("p", "alert grown-alert", data.notes[0]),
    data.rows.length && make("section", "cleanable grown-list", null, make("h2", "", t("grown.list")),
      ...data.rows.map(r => make("details", "", null,
        make("summary", "", null, make("span", "name", r.label), make("span", "value", r.size_text)),
        make("p", "grown-path", r.shown),
        make("p", "dim", [t("grown.share", { share: r.share }), r.split].filter(Boolean).join(". ")),
        r.biggest && make("p", "dim", r.biggest),
        make("p", "", r.what),
        make("p", "", r.can),
        grownOpen(r.path)))),
    data.rows.length && make("p", "note", t("grown.never")),
    ...data.notes.slice(data.stopped ? 1 : 0).map(n => make("p", "note", n)),
    make("details", "grown-where", null, make("summary", "", t("grown.where")),
      make("ul", "", null, ...data.roots.map(r => make("li", "", r)))),
  ].filter(Boolean);
}

/** A button that shows the folder in the file explorer. */
function grownOpen(folder) {
  const failed = make("p", "alert", t("grown.cannot_open"));
  failed.hidden = true;
  const open = button("plain", t("grown.open"), async () => {
    let ok = false;
    try {
      ok = (await (await post("grown/open", [["folder", folder]])).json()).ok;
    } catch (error) {
      console.error(error);
    }
    failed.hidden = ok;
  });
  return make("p", "", null, open, failed);
}
