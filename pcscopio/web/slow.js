"use strict";

// The last answer and a watch still running, kept while going to other views and back.
let slowAnswer = null, slowWatch = null, slowEnds = 0;
const SLOW_SECONDS = 30;

function slowView() {
  const mine = turn;
  const start = button("primary", t("slow.start"), watch);
  const bar = make("progress"), left = make("p");
  bar.max = SLOW_SECONDS;
  const working = make("div", "working", null, bar, left, make("p", "note", t("slow.watching_note")));
  const result = make("section", "slow-result");
  result.setAttribute("role", "status");
  working.hidden = true;
  page.replaceChildren(make("h1", "", t("slow.question")), make("p", "note", t("slow.intro")), start, working, result);

  function countdown() {
    if (mine !== turn || !slowWatch) return;
    const remaining = Math.max(Math.ceil((slowEnds - Date.now()) / 1000), 0);
    bar.value = SLOW_SECONDS - remaining;
    left.textContent = t("slow.watching", { seconds: remaining });
    setTimeout(countdown, 250);
  }

  function watch() {
    if (!slowWatch) {
      slowEnds = Date.now() + SLOW_SECONDS * 1000;
      const asked = lang;
      slowWatch = post("slow").then(r => r.json()).then(data => (slowAnswer = { lang: asked, data }))
        .finally(() => { slowWatch = null; });
    }
    wait();
  }

  async function wait() {
    start.disabled = true;
    working.hidden = false;
    result.replaceChildren();
    $("failed").hidden = true;
    countdown();
    try {
      const answer = await slowWatch;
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
    start.textContent = t("slow.again");
    // Words come from the server, so an answer in the other language waits for the next watch.
    if (answer && answer.lang === lang) result.replaceChildren(...slowResult(answer.data));
  }

  if (slowWatch) wait(); else show(slowAnswer);
}

function slowResult(data) {
  const go = view => view && button("plain", t("slow.go." + view), () => open(view));
  const see = id => button("plain", t("slow.open"), () => { chosen = id; open("programs"); });
  const columns = `${t("slow.column.cpu")} · ${t("slow.column.io")} · ${t("slow.column.memory")}`;
  return [
    make("div", "command-verdict l-" + data.level, null, make("h2", "", data.headline), make("p", "", data.summary)),
    data.findings.length && make("h2", "", t("slow.found")),
    data.findings.length && make("ul", "sentences", null, ...data.findings.map(f => {
      const tip = f.who.map(w => w.tip).find(Boolean) || f.tip;
      return make("li", "l-" + f.level, null, make("h2", "", f.title), make("p", "", f.detail),
        ...f.who.map(w => make("div", "slow-who", null, make("p", "", w.text), see(w.program))),
        make("p", "tip", tip), go(f.view));
    })),
    slowTimeline(data.timeline),
    data.busiest.length && make("h2", "", t("slow.busiest")),
    data.busiest.length && make("p", "note", columns),
    data.busiest.length && make("ul", "list slow-busiest", null, ...data.busiest.slice(0, 8).map(p => {
      const row = button("", null, () => { chosen = p.program; open("programs"); });
      const figures = [p.cpu_text, p.io_text, p.memory_text].join(" · ");
      row.append(make("span", "name", p.name), make("span", "value", figures));
      row.title = columns;
      return make("li", "", null, row);
    })),
    data.hints.length && make("h2", "", t("slow.hints")),
    data.hints.length && make("ul", "sentences slow-hints", null, ...data.hints.map(h =>
      make("li", "", null, make("h2", "", h.title), make("p", "", h.detail), go(h.view)))),
    ...data.notes.map(n => make("p", "note", n)),
  ].filter(Boolean);
}

/** One strip per measure, second by second. The numbers beside it say the same in words. */
function slowTimeline(timeline) {
  const W = 300, H = 40;
  const points = values => values.map((v, i) =>
    `${(i * W / Math.max(values.length - 1, 1)).toFixed(1)},${(H - v * H / 100).toFixed(1)}`).join(" ");
  const culprit = timeline.lanes.find(l => l.culprit)?.culprit;
  return make("section", "slow-timeline", null,
    make("h2", "", t("slow.timeline")),
    make("p", "note", culprit ? t("slow.timeline_note", { name: culprit.name }) : t("slow.timeline_plain")),
    ...timeline.lanes.map(lane => {
      const drawing = svg("svg", { viewBox: `0 0 ${W} ${H}`, preserveAspectRatio: "none", "aria-hidden": "true" });
      drawing.append(svg("polygon", { class: "area", points: `0,${H} ${points(lane.values)} ${W},${H}` }));
      if (lane.culprit) drawing.append(svg("polyline", { class: "culprit", points: points(lane.culprit.values) }));
      return make("div", "slow-lane", null, make("span", "name", lane.name), drawing, make("span", "value", lane.text));
    }));
}
