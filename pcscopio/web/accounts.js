"use strict";

/** Accounts: one card per account that can sign in, the ones to look at first. */
function accountsView() {
  const headline = make("h1"), summary = make("p", "accounts-summary"), cards = make("div", "accounts-grid");
  const notes = make("div", "accounts-notes");
  page.append(headline, summary, make("p", "note", t("accounts.intro")), cards, notes);

  const draw = whenChanged(data => {
    headline.textContent = data.headline;
    summary.textContent = data.summary;
    cards.replaceChildren(...data.cards.map(accountsCard));
    notes.replaceChildren(...data.notes.map(n => make("p", "note", n)));
  });
  return data => { draw(data); return 60000; };
}

function accountsCard(c) {
  const facts = make("dl", "health-facts", null,
    ...c.facts.map(([label, value]) => make("div", "", null, make("dt", "", label), make("dd", "", value))));
  return make("section", "card accounts-card l-" + c.level, null,
    make("h2", "", c.name),
    make("p", "accounts-tags", null, ...c.tags.map(tag => make("span", "", tag))),
    make("h3", "health-title", c.title),
    make("p", "", c.detail),
    c.tip && make("p", "tip", c.tip),
    facts);
}
