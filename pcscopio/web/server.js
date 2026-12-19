"use strict";

/** Server review: what to fix first, each with the command to fix it, and what is fine folded away. */
function serverView() {
  const headline = make("h1"), summary = make("p", "note"), body = make("div", "server");
  page.append(headline, summary, body);

  const check = c => make("li", "l-" + c.level, null, make("h2", "", c.title), make("p", "", c.detail),
    c.fix && make("div", "server-fix", null, make("h3", "", t("server.fix")),
      // Lines ending in a colon explain; the others are commands.
      ...c.fix.split("\n").map(line => line.endsWith(":") ? make("p", "", line) : make("code", "", line))));

  const draw = whenChanged(data => {
    headline.textContent = data.headline;
    summary.textContent = data.summary;
    if (data.system !== "linux") {
      body.replaceChildren(make("ul", "server-list", null, ...data.list.map(l => make("li", "", l))),
        ...data.notes.map(n => make("p", "note", n)),
        make("div", "server-actions", null,
          VIEWS.command && button("plain", t("server.windows.commands"), () => open("command")),
          VIEWS.permissions && button("plain", t("server.windows.permissions"), () => open("permissions"))));
      return;
    }
    const todo = data.checks.filter(c => c.level !== "ok"), fine = data.checks.filter(c => c.level === "ok");
    body.replaceChildren(...[
      make("ul", "sentences", null, ...todo.map(check)),
      todo.some(c => c.fix) && make("p", "note", t("server.copy_note")),
      fine.length && make("details", "server-fine", null,
        make("summary", "", `${t("server.fine_title")} (${fine.length})`),
        make("ul", "sentences", null, ...fine.map(check))),
      ...data.notes.map(n => make("p", "note", n))].filter(Boolean));
  });
  return data => { draw(data); return 120000; };
}
