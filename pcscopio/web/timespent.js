"use strict";

/** Time spent: the programs that were longest in front, with a bar each, and what that record is. */
function timespentView() {
  const headline = make("h1"), intro = make("p", "note"), list = make("ul", "timespent-list");
  const more = make("p", "dim"), facts = make("dl", "figures timespent-facts"), notes = make("div", "timespent-notes");
  const compare = make("p", "note timespent-compare", null, make("span", "", t("timespent.compare") + " "),
    button("plain", t("ui.tab.usage"), () => open("usage")));
  page.append(headline, intro, list, more, facts, compare, notes);

  const draw = whenChanged(data => {
    headline.textContent = data.headline;
    intro.textContent = data.intro;
    list.replaceChildren(...data.programs.map(p => {
      const bar = make("meter");
      bar.value = p.share;
      bar.setAttribute("aria-label", `${p.name}: ${p.amount}`);
      const name = make("span", "name", p.name);
      if (p.path) name.title = p.path;
      return make("li", "", null, make("div", "timespent-top", null, name, make("span", "value", p.amount)), bar,
        p.details && make("small", "", p.details));
    }));
    more.textContent = data.more ? t("timespent.more", { n: data.more }) : "";
    more.hidden = !data.more;
    facts.replaceChildren(...data.facts.map(([label, value]) =>
      make("div", "", null, make("dt", "", label), make("dd", "", value))));
    facts.hidden = !data.facts.length;
    compare.hidden = data.system !== "windows";
    notes.replaceChildren(...data.notes.map(n => make("p", "note", n)));
  });
  return data => { draw(data); return 300000; };
}
