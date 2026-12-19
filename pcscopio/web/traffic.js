"use strict";

/** Which programs use the internet? On Windows, the 30 days it keeps; on Linux, the computer live and who talks. */
function trafficView() {
  const headline = make("h1"), summary = make("p", "note"), live = make("section", "traffic-live");
  const programs = make("section"), history = make("section", "traffic-history"), notes = make("div");
  page.append(headline, summary, live, programs, history, notes);

  const drawPrograms = whenChanged(list => {
    programs.hidden = !list;
    if (!list) return;
    programs.replaceChildren(make("h2", "", t("traffic.programs")), make("p", "note", t("traffic.programs_note")),
      list.length ? make("ul", "list", null, ...list.map(p => make("li", "", null,
        make("div", p.now ? "" : "traffic-past", null, make("span", "name", p.name), make("span", "value", p.when),
          p.companies && make("small", "", p.companies)))))
        : make("p", "dim", t("traffic.none")));
  });

  const drawHistory = whenChanged(h => {
    history.hidden = !h;
    if (!h) return;
    const list = rows => make("ul", "list", null, ...rows.map(trafficRow));
    history.replaceChildren(make("h2", "", t("traffic.history.title", { days: 30 })), list(h.rows),
      ...h.more.length ? [make("details", "", null,
        make("summary", "", t("traffic.history.fold", { n: h.more.length })), list(h.more))] : []);
  });

  return data => {
    headline.textContent = data.headline;
    summary.textContent = data.summary;
    summary.hidden = !data.summary;
    const l = data.live;
    live.hidden = !l;
    if (l) {
      live.replaceChildren(make("h2", "", t("traffic.live")),
        trafficLane(t("traffic.down"), l.down, l.down_now, "down"),
        trafficLane(t("traffic.up"), l.up, l.up_now, "up"),
        l.since && make("p", "note", l.since));
    }
    drawPrograms(l ? data.programs : null);
    drawHistory(data.history);
    notes.replaceChildren(...data.notes.map(n => make("p", "note", n)));
    // The Windows record changes slowly and takes seconds to read.
    return l ? 3000 : 300000;
  };
}

/** One program: its name and total, a bar beside the biggest, what came in and out, and where its file is. */
function trafficRow(r) {
  const bar = make("span", "traffic-bar");
  bar.style.width = (r.bar * 100).toFixed(1) + "%";
  return make("li", "", null, make("div", "", null, make("span", "name", r.name), make("span", "value", r.total),
    make("span", "traffic-track", null, bar), make("small", "", r.detail),
    r.file && make("small", "traffic-file", r.file)));
}

/** One strip per direction, scaled to its own highest moment. The number beside it says the same in words. */
function trafficLane(name, values, text, kind) {
  const W = 300, H = 40, top = Math.max(...values, 1);
  const points = values.map((v, i) =>
    `${(i * W / Math.max(values.length - 1, 1)).toFixed(1)},${(H - v * H / top).toFixed(1)}`).join(" ");
  const drawing = svg("svg", { viewBox: `0 0 ${W} ${H}`, preserveAspectRatio: "none", "aria-hidden": "true" });
  if (values.length > 1) {
    drawing.append(svg("polygon", { class: "traffic-" + kind, points: `0,${H} ${points} ${W},${H}` }));
  }
  return make("div", "slow-lane traffic-lane", null, make("span", "name", name), drawing, make("span", "value", text));
}
