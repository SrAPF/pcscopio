"use strict";

const ERROR_EXAMPLES = {
  access: "0x80070005",
  blue: "Your PC ran into a problem and needs to restart.\nStop code: CRITICAL_PROCESS_DIED",
  web: "This site can't be reached\nDNS_PROBE_FINISHED_NXDOMAIN",
};
let errorText = "";    // kept while going to other views and back

function errorView() {
  const mine = turn;
  let asked = 0;
  const box = make("textarea"), label = make("label", "dim", t("error.box"));
  Object.assign(box, { id: "error-text", rows: 4, maxLength: 20000, spellcheck: false, value: errorText,
    placeholder: t("error.placeholder") });
  box.setAttribute("autocapitalize", "off");
  box.setAttribute("aria-keyshortcuts", "Control+Enter");
  label.htmlFor = box.id;
  const result = make("section", "command-result error-result");
  result.setAttribute("role", "status");
  const examples = make("p", "command-examples", t("error.examples"), ...Object.keys(ERROR_EXAMPLES).map(name =>
    button("plain", t("error.example." + name), () => { box.value = ERROR_EXAMPLES[name]; explain(); })));
  page.replaceChildren(make("h1", "", t("error.question")), make("p", "note", t("error.intro")),
    make("div", "command-ask", null, label, box, button("primary", t("error.explain"), explain), examples), result);
  box.oninput = () => { errorText = box.value; };
  box.onkeydown = e => {
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); explain(); }
  };

  async function explain() {
    errorText = box.value;
    const now = ++asked;
    $("failed").hidden = true;
    try {
      const data = await (await ask("error", [], { method: "POST", body: errorText })).json();
      if (mine !== turn || now !== asked) return;
      if (data.empty) { result.replaceChildren(); box.focus(); return; }
      result.replaceChildren(...errorResult(data));
    } catch (error) {
      console.error(error);
      if (mine === turn) $("failed").hidden = false;
    }
  }
  if (errorText.trim()) explain();
}

function errorResult(data) {
  return [
    make("h2", "", data.headline),
    data.tips.length && make("ul", "error-tips", null, ...data.tips.map(tip => make("li", "", tip))),
    data.findings.length && make("ol", "error-findings", null, ...data.findings.map(errorFinding)),
    data.more && make("p", "note", data.more),
    data.cut && make("p", "note", data.cut),
    make("p", "note", data.notice),
  ].filter(Boolean);
}

function errorFinding(f) {
  return make("li", "error-finding" + (f.known ? "" : " error-unknown"), null,
    make("p", "dim", f.origin),
    make("p", "error-code", null, make("code", "", f.found),
      f.code && f.code !== f.found && make("span", "dim", f.code)),
    make("h3", "", f.title),
    f.official && make("p", "error-official", f.official),
    make("p", "", f.what),
    f.parts.length && make("ul", "error-parts", null, ...f.parts.map(part => make("li", "", part))),
    make("p", "error-steps-title", t("error.steps")),
    make("ol", "error-steps", null, ...f.steps.map(step => make("li", "", step))));
}
