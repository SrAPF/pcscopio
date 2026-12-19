"use strict";

/** Full speed? Links running slower than they could, then the ones at full speed and the ones I can't tell. */
function linksView() {
  const headline = make("h1"), body = make("div", "links");
  page.append(headline, make("p", "note", t("links.intro")), body);

  const draw = whenChanged(data => {
    headline.textContent = data.headline;
    body.replaceChildren(...[
      data.findings.length && make("section", "", null, make("h2", "", t("links.found_title")),
        make("ul", "sentences", null, ...data.findings.map(f => make("li", "l-" + f.level, null,
          make("h2", "", f.title),
          make("p", "", f.now),
          make("p", "", `${t("links.label.cause")}: ${f.cause}`),
          make("p", "", `${t("links.label.try")}: ${f.try}`),
          f.id === "band" && button("plain", t("links.see_wifi"), () => open("wifi")))))),
      linksList(t("links.fine_title"), data.fine, "ok"),
      linksList(t("links.unknown_title"), data.unknown, "unknown"),
      ...data.checked.map(c => make("p", "note", c)),
    ].filter(Boolean));
  });
  return data => { draw(data); return 30000; };
}

function linksList(title, lines, level) {
  return lines.length && make("section", "", null, make("h2", "", title),
    make("ul", "sentences", null, ...lines.map(line => make("li", "l-" + level, null, make("span", "", line)))));
}
