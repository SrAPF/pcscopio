"use strict";

/** Who can get in? The ways in first, then the programs other computers can reach, then the rest folded away. */
function remoteView() {
  const headline = make("h1"), summary = make("p", "note"), body = make("div", "remote");
  page.append(headline, summary, body);

  const toPrograms = key => key && VIEWS.programs &&
    button("plain", t("remote.see_program"), () => { chosen = key; open("programs"); });

  const item = (level, title, lines, blocks, how, ...actions) => make("li", "l-" + level, null,
    make("h2", "", title), ...lines.map(l => make("p", "", l)), ...blocks, how && make("p", "tip", how),
    make("div", "remote-actions", null, ...actions));

  const program = p => item(p.level, p.name, [p.what],
    p.ports.map(port => make("div", "remote-port l-" + port.level, null, make("h3", "", port.title),
      make("p", "", `${port.reach} ${port.firewall}`))),
    p.how, toPrograms(p.key),
    make("details", "", null, make("summary", "", t("remote.technical")),
      make("ul", "remote-tech", null, ...[p.path, ...p.ports.map(x => `${x.port}: ${x.addresses.join(", ")}`)]
        .filter(Boolean).map(x => make("li", "", x)))));

  const draw = whenChanged(data => {
    headline.textContent = data.headline;
    summary.textContent = data.summary;
    const parts = [];
    if (data.access.length) {
      parts.push(make("h2", "remote-title", t("remote.access_title")), make("ul", "sentences", null,
        ...data.access.map(a => item(a.level, a.title, a.lines, [], a.how, toPrograms(a.key),
          a.link && VIEWS[a.link] && button("plain", t("remote.sharing.link"), () => open(a.link))))));
    }
    if (data.programs.length) {
      parts.push(make("h2", "remote-title", t("remote.open_title")),
        make("ul", "sentences", null, ...data.programs.map(program)));
    }
    if (data.stopped.length) {
      parts.push(make("details", "remote-folded", null, make("summary", "", data.stopped_title),
        make("ul", "sentences", null, ...data.stopped.map(program))));
    }
    if (data.local.length) {
      parts.push(make("details", "remote-folded", null, make("summary", "", data.local_title),
        make("ul", "remote-tech", null, ...data.local.map(n => make("li", "", n)))));
    }
    parts.push(...data.notes.map(n => make("p", "note", n)));
    body.replaceChildren(...parts);
  });
  return data => { draw(data); return 30000; };
}
