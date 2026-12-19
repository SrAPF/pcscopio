"use strict";

/** What is plugged in by USB? Cards for what is plugged in now, then what was plugged in before and what is inside. */
function usbView() {
  const headline = make("h1"), intro = make("p", "note", t("usb.intro"));
  const now = make("div", "health"), drives = make("section", "usb-part"), before = make("section", "usb-part");
  const inside = make("details", "usb-part"), notes = make("div", "health-notes");
  page.append(headline, intro, now, drives, before, inside, notes);

  const draw = whenChanged(data => {
    headline.textContent = data.headline;
    now.replaceChildren(...data.now.map(usbCard));
    if (!data.now.length) now.append(make("p", "dim", t("usb.empty")));
    drives.hidden = !data.drives.length;
    drives.replaceChildren(make("h2", "", t("usb.drives")), make("ul", "list usb-list", null,
      ...data.drives.map(d => make("li", "", null, make("div", "", null,
        make("span", "name", d.label ? `${d.name}  ${d.label}` : d.name), make("span", "value", d.size))))));
    before.hidden = !data.before.length && !data.before_note;
    before.replaceChildren(make("h2", "", data.before_title), make("p", "note", data.before_note),
      make("ul", "list usb-list", null, ...data.before.map(usbRow)), data.more && make("p", "note", data.more));
    inside.hidden = !data.inside.length;
    inside.replaceChildren(make("summary", "", `${t("usb.inside_title")} (${data.inside.length})`),
      make("p", "note", t("usb.inside_note")), make("ul", "list usb-list", null, ...data.inside.map(usbRow)));
    notes.replaceChildren(...data.notes.map(n => make("p", "note", n)));
  });
  return data => { draw(data); return 15000; };
}

function usbFacts(facts) {
  return facts.length && make("dl", "health-facts", null,
    ...facts.map(([label, value]) => make("div", "", null, make("dt", "", label), make("dd", "", value))));
}

function usbCard(x) {
  return make("section", "card health-card " + (x.problem ? "l-critical" : "l-ok"), null,
    make("div", "", null, make("h2", "", x.name), make("p", "category", x.what)),
    x.warning && make("p", "alert", x.warning),
    x.warning && button("plain", t("usb.see_problems"), () => open("problems")),
    usbFacts(x.facts));
}

function usbRow(x) {
  const row = make("details", "", null, make("summary", "", null, make("span", "name", x.name),
    make("span", "value", x.when)), make("p", "dim", x.what), usbFacts(x.facts));
  return make("li", "", null, row);
}
