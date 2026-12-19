"use strict";

// The last answer and a question still running, kept while going to other views and back.
let upnpAnswer = null, upnpWatch = null;

function upnpView() {
  const mine = turn;
  const start = button("primary", t("upnp.start"), look);
  const working = make("div", "working", null, make("progress"), make("p", "", t("upnp.looking")));
  const result = make("section", "upnp-result");
  result.setAttribute("role", "status");
  working.hidden = true;
  page.replaceChildren(make("h1", "", t("upnp.question")), make("p", "note", t("upnp.intro")),
    make("p", "note", t("upnp.what")), start, working, result);

  function look() {
    if (!upnpWatch) {
      const asked = lang;
      upnpWatch = post("upnp").then(r => r.json()).then(data => (upnpAnswer = { lang: asked, data }))
        .finally(() => { upnpWatch = null; });
    }
    wait();
  }

  async function wait() {
    start.disabled = true;
    working.hidden = false;
    result.replaceChildren();
    $("failed").hidden = true;
    try {
      const answer = await upnpWatch;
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
    if (!answer) return;
    start.textContent = t("upnp.again");
    // Words come from the server, so an answer in the other language waits for the next question.
    if (answer.lang === lang) result.replaceChildren(...upnpResult(answer.data));
  }

  if (upnpWatch) wait(); else show(upnpAnswer);
}

function upnpResult(data) {
  return [
    make("h2", "", data.headline),
    data.summary && make("p", "note", data.summary),
    data.router.length && make("dl", "health-facts", null,
      ...data.router.map(([label, value]) => make("div", "", null, make("dt", "", label), make("dd", "", value)))),
    data.mappings.length && make("ul", "sentences", null, ...data.mappings.map(m => make("li", "l-" + m.level, null,
      make("h2", "", `${m.port} · ${m.program}`),
      make("p", "", `${m.who}: ${m.details.join(" · ")}`),
      m.risk && make("p", "", m.risk)))),
    ...data.notes.map(n => make("p", "note", n)),
  ].filter(Boolean);
}
