"use strict";

// The last answer and a search still running, kept while going to other views and back.
let devicesAnswer = null, devicesWatch = null;

function devicesView() {
  const mine = turn;
  const start = button("primary", t("devices.start"), look);
  const bar = make("progress");
  const working = make("div", "working", null, bar, make("p", "", t("devices.looking")));
  const result = make("section", "devices-result");
  result.setAttribute("role", "status");
  working.hidden = true;
  page.replaceChildren(make("h1", "", t("devices.question")), make("p", "note", t("devices.intro")),
    make("p", "note", t("devices.warning")), start, working, result);

  function look() {
    if (!devicesWatch) {
      const asked = lang;
      devicesWatch = post("devices").then(r => r.json()).then(data => (devicesAnswer = { lang: asked, data }))
        .finally(() => { devicesWatch = null; });
    }
    wait();
  }

  async function wait() {
    start.disabled = true;
    working.hidden = false;
    result.replaceChildren();
    $("failed").hidden = true;
    try {
      const answer = await devicesWatch;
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
    start.textContent = t("devices.again");
    // Words come from the server, so an answer in the other language waits for the next search.
    if (answer.lang === lang) result.replaceChildren(...devicesResult(answer.data));
  }

  if (devicesWatch) wait(); else show(devicesAnswer);
}

function devicesResult(data) {
  return [
    make("h2", "", data.headline),
    make("p", "note", data.summary),
    data.devices.length && make("ul", "list devices-list", null, ...data.devices.map(d => make("li", "", null,
      make("div", d.unknown ? "devices-unknown" : "", null,
        make("span", "name", d.title), make("span", "value", d.ip),
        make("small", "", [d.maker, d.mac, ...d.tags].filter(Boolean).join(" · ")))))),
    ...data.notes.map(n => make("p", "note", n)),
  ].filter(Boolean);
}
