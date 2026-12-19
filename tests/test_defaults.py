"""Tests of "Which program opens each kind of file and link?"."""
import os

from pcscopio import defaults, texts
from tools.sample import defaults as sample


def test_windows_kinds():
    def one(chosen="", progid="", executable="", friendly="", installed=("Brave", ".pdf", "PDF.Old"), what=".pdf"):
        return defaults.windows_kind("pdf", what, chosen, progid, executable, friendly, lambda p: p in installed)
    exe = os.__file__  # a file that exists everywhere
    assert one("AppXgone", "Undecided")["choice"] == "gone"
    assert one(progid="Undecided", executable="C:\\Windows\\system32\\OpenWith.exe")["choice"] == "ask"
    assert one()["choice"] == "unknown" and one(installed=())["choice"] == "none"
    assert one(what="msteams", installed=())["choice"] == "unknown"
    gone = one("PDF.Old", "PDF.Old", "C:\\Nowhere\\gone.exe", "Old PDF")
    assert (gone["choice"], gone["path"]) == ("gone", "C:\\Nowhere\\gone.exe")
    mine = one("Brave", "Brave", exe, "Brave")
    assert (mine["choice"], mine["program"], mine["path"]) == ("user", "Brave", exe)
    store = one(progid="AppX123", friendly="Photos")
    assert (store["choice"], store["store"], store["path"]) == ("system", True, "")


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as file:
        file.write(text)


def test_linux_lists_in_order(tmp_path, monkeypatch):
    home, system = tmp_path / "home", tmp_path / "usr"
    for name in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    monkeypatch.setenv("XDG_CONFIG_DIRS", str(tmp_path / "etc"))
    monkeypatch.setenv("XDG_DATA_HOME", str(home / ".local"))
    monkeypatch.setenv("XDG_DATA_DIRS", str(system))
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "ubuntu:GNOME")
    apps = system / "applications"
    write(str(apps / "firefox.desktop"), "[Desktop Entry]\nName=Firefox\nName[es]=Firefox ES\n"
                                         "Categories=Network;WebBrowser;\n")
    write(str(apps / "org.gnome.Evince.desktop"), "[Desktop Entry]\nName=Document Viewer\n")
    write(str(apps / "kde" / "okular.desktop"), "[Desktop Entry]\nName=Okular\n")
    write(str(home / ".config" / "gnome-mimeapps.list"),
          "[Default Applications]\nx-scheme-handler/https=gone.desktop;firefox.desktop;\n"
          "application/pdf=removed.desktop\n")
    write(str(apps / "defaults.list"), "[Default Applications]\napplication/pdf=org.gnome.Evince.desktop\n"
                                       "image/png=kde-okular.desktop\ntext/plain=missing.desktop\n")
    write(str(apps / "mimeinfo.cache"), "[MIME Cache]\ntext/plain=org.gnome.TextEditor.desktop;\n")
    found = {k["what"]: k for k in defaults._linux()}
    assert (found["https"]["choice"], found["https"]["program"]["es"], found["https"]["browser"]) == \
        ("user", "Firefox ES", True)
    assert (found[".pdf"]["choice"], found[".pdf"]["program"]["en"]) == ("system", "Document Viewer")
    assert found[".png"]["program"]["en"] == "Okular"
    assert found[".txt"]["choice"] == "system" and found["mailto"]["choice"] == "none"
    assert "tel" not in found  # calls only when something handles them


def test_linux_choice_gone(tmp_path, monkeypatch):
    for name in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / ".config"))
    monkeypatch.setenv("XDG_DATA_DIRS", str(tmp_path / "none"))
    write(str(tmp_path / ".config" / "mimeapps.list"), "[Default Applications]\napplication/pdf=removed.desktop\n")
    assert {k["what"]: k["choice"] for k in defaults._linux()}[".pdf"] == "gone"


def test_tells_the_sample_in_both_languages():
    for lang in texts.LANGUAGES:
        told = defaults.tell(sample.look(), lang)
        assert told["headline"] == texts.t(lang, "defaults.headline.gone_one", n=1)
        assert len(told["findings"]) == 3  # gone, PDF in a browser, asks
        assert [s["id"] for s in told["sections"]] == list(defaults.GROUPS)
    told = defaults.tell({"system": "linux", "kinds": []}, "en")
    assert told["headline"] == texts.t("en", "defaults.headline.unreadable") and not told["sections"]


def test_headline_names_the_browser():
    data = sample.look()
    data["kinds"] = [k for k in data["kinds"] if k["choice"] != "gone"]
    assert "Firefox" in defaults.tell(data, "en")["headline"]


def test_texts_match():
    en, es = (texts.texts(lang) for lang in texts.LANGUAGES)
    mine = {k for k in en if k.startswith("defaults.")}
    assert mine == {k for k in es if k.startswith("defaults.")}


def test_console(capsys):
    defaults.show(defaults.tell(sample.look(), "en"), "en", True)
    assert "Firefox" in capsys.readouterr().out


def test_real_look_does_not_fail():
    data = defaults.look()
    assert data["system"] in ("windows", "linux") and isinstance(data["kinds"], list)
