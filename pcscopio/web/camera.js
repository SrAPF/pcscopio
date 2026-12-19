"use strict";

/** Why doesn't the camera work? The most likely cause, every check made, the cameras and who used them. */
function cameraView() {
  const headline = make("h1"), checks = make("ul", "sentences"), cameras = make("section", "camera-part");
  const apps = make("section", "camera-part"), notes = make("div");
  page.append(headline, make("p", "note", t("camera.intro")), checks, cameras, apps, notes);

  const draw = whenChanged(data => {
    headline.textContent = data.headline;
    checks.replaceChildren(...data.checks.map(c => make("li", "l-" + c.level, null,
      make("h2", "", c.title), make("p", "", c.detail))));
    cameras.replaceChildren(...(data.cameras.length ? [make("h2", "", t("camera.cameras")),
      make("ul", "list", null, ...data.cameras.map(c => make("li", "", null, make("div", "l-" + c.level, null,
        make("span", "name", c.name), make("span", "value", c.state_text), c.facts && make("small", "", c.facts)))))]
      : []));
    apps.replaceChildren(make("h2", "", t("camera.apps")), data.apps.length
      ? make("ul", "list", null, ...data.apps.map(a => make("li", "", null, make("div", a.now ? "l-warning" : "", null,
        make("span", "name", a.name), make("span", "value", a.when)))))
      : make("p", "dim", t("camera.no_apps")));
    notes.replaceChildren(...data.notes.map(n => make("p", "note", n)));
  });
  return data => { draw(data); return 10000; };
}
