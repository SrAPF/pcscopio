"use strict";

// The last answer and a search still running, kept while going to other views and back.
let duplicatesAnswer = null, duplicatesWatch = null, duplicatesSince = 0;

/** Are repeated files taking up space? Groups of files that look the same, by the space they could free. */
function duplicatesView() {
  const mine = turn;
  const headline = make("h1", "", t("duplicates.question"));
  const start = button("primary", t("duplicates.start"), search);
  const bar = make("progress"), elapsed = make("p");
  const working = make("div", "working", null, bar, elapsed, make("p", "note", t("duplicates.looking_note")));
  const result = make("section", "duplicates");
  result.setAttribute("role", "status");
  working.hidden = true;
  page.replaceChildren(headline, make("p", "note", t("duplicates.intro")), start, working, result);

  function tick() {
    if (mine !== turn || !duplicatesWatch) return;
    elapsed.textContent = t("duplicates.looking", { seconds: Math.round((Date.now() - duplicatesSince) / 1000) });
    setTimeout(tick, 500);
  }

  function search() {
    if (!duplicatesWatch) {
      duplicatesSince = Date.now();
      const asked = lang;
      duplicatesWatch = post("duplicates").then(r => r.json()).then(data => (duplicatesAnswer = { lang: asked, data }))
        .finally(() => { duplicatesWatch = null; });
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
      const answer = await duplicatesWatch;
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
    start.textContent = t("duplicates.again");
    // Words come from the server, so an answer in the other language waits for the next search.
    if (!answer || answer.lang !== lang) return;
    headline.textContent = answer.data.headline;
    result.replaceChildren(...duplicatesResult(answer.data));
  }

  if (duplicatesWatch) wait(); else show(duplicatesAnswer);
}

function duplicatesResult(data) {
  return [
    make("p", "", data.summary),
    data.found && make("div", "duplicates-honest", null, make("p", "", t("duplicates.honest")), make("p", "", data.how)),
    data.pairs.length && make("h2", "", t("duplicates.pairs")),
    data.pairs.length && make("ul", "duplicates-groups", null, ...data.pairs.map(p => make("li", "", null,
      make("p", "", p.text), ...p.folders.map(f => duplicatesFolder(f))))),
    data.groups.length && make("h2", "", t("duplicates.groups")),
    data.groups.length && make("ul", "duplicates-groups", null, ...data.groups.map(g => make("li", "", null,
      make("div", "duplicates-head", null, make("h3", "", g.name), make("span", "value", t("duplicates.free", { size: g.free_text }))),
      make("p", "note", `${g.count_text}. ${g.why}`),
      make("ul", "duplicates-files", null, ...g.files.map(f => make("li", "", null,
        make("span", "name", f.name), make("small", "", t("duplicates.changed", { date: f.modified_text })),
        duplicatesFolder(f.folder))))))),
    ...data.notes.map(n => make("p", "note", n)),
    make("details", "duplicates-where", null, make("summary", "", t("duplicates.where")),
      make("ul", "", null, ...data.roots.map(r => make("li", "", r)))),
  ].filter(Boolean);
}

/** The folder written out, and a button that shows it in the file explorer. */
function duplicatesFolder(folder) {
  const failed = make("p", "alert", t("duplicates.cannot_open"));
  failed.hidden = true;
  const open = button("plain", t("duplicates.open"), async () => {
    let ok = false;
    try {
      ok = (await (await post("duplicates/open", [["folder", folder]])).json()).ok;
    } catch (error) {
      console.error(error);
    }
    failed.hidden = ok;
  });
  return make("div", "duplicates-folder", null, make("span", "", folder), open, failed);
}
