"""Tests of "Sources"."""
import json

import pytest

from pcscopio import sources, texts
from tools.sample import sources as sample


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_apt_sources(tmp_path):
    write(tmp_path / "etc/apt/sources.list",
          "deb http://archive.ubuntu.com/ubuntu noble main universe\n# deb http://old.example.com/x stable main\n"
          "deb-src http://archive.ubuntu.com/ubuntu noble main\n"
          "deb http://ftp.uni-example.de/ubuntu/ noble-updates main\n")
    write(tmp_path / "etc/apt/sources.list.d/google-chrome.list",
          "deb [arch=amd64 signed-by=/usr/share/keyrings/google.gpg] "
          "https://dl.google.com/linux/chrome/deb/ stable main\n")
    write(tmp_path / "etc/apt/sources.list.d/someone-ubuntu-tools-noble.sources",
          "Types: deb\nURIs: https://ppa.launchpadcontent.net/someone/tools/ubuntu/\nSuites: noble\n"
          "Components: main\n\nTypes: deb\nURIs: https://off.example.com/repo\nSuites: stable\nEnabled: no\n")
    write(tmp_path / "etc/apt/sources.list.d/ubuntu.sources",
          "Types: deb\nURIs: http://security.ubuntu.com/ubuntu\nSuites: noble-security\nComponents: main\n")
    repos = {r["label"]: r for r in sources.apt_sources(str(tmp_path), "noble")}
    assert repos["dl.google.com"]["kind"] == "other" and repos["dl.google.com"]["files"] == ["google-chrome.list"]
    assert repos["ppa:someone/tools"]["kind"] == "ppa"
    assert repos["archive.ubuntu.com"]["kind"] == "distro" and repos["security.ubuntu.com"]["kind"] == "distro"
    assert repos["ftp.uni-example.de"]["kind"] == "mirror"
    assert "off.example.com" not in repos and "old.example.com" not in repos


def test_packages_of_an_added_source(tmp_path):
    write(tmp_path / "var/lib/dpkg/status",
          "Package: google-chrome-stable\nStatus: install ok installed\nVersion: 1\n\n"
          "Package: nano\nStatus: install ok installed\n\nPackage: gone\nStatus: deinstall ok config-files\n")
    write(tmp_path / "var/lib/apt/lists/dl.google.com_linux_chrome_deb_dists_stable_main_binary-amd64_Packages",
          "Package: google-chrome-stable\nVersion: 1\n\nPackage: google-chrome-beta\nVersion: 1\n")
    write(tmp_path / "etc/apt/sources.list", "deb https://dl.google.com/linux/chrome/deb/ stable main\n")
    data = sources._linux(str(tmp_path), str(tmp_path / "home"))
    assert data["manager"] == "apt" and data["groups"][0]["count"] == 2
    assert data["repos"][0]["packages"] == ["google-chrome-stable"]
    told = sources.tell(data, "en")
    assert told["headline"] == texts.t("en", "sources.headline.repo")
    assert "google-chrome-stable" in told["sections"][-1]["items"][0]["detail"]


def test_rpm_sources(tmp_path):
    write(tmp_path / "etc/yum.repos.d/fedora.repo",
          "[fedora]\nname=Fedora\nmetalink=https://mirrors.fedoraproject.org/metalink?repo=fedora\nenabled=1\n"
          "[fedora-debuginfo]\nmetalink=https://mirrors.fedoraproject.org/x\nenabled=0\n")
    write(tmp_path / "etc/yum.repos.d/vscode.repo",
          "[code]\nname=VS Code\nbaseurl=https://packages.microsoft.com/yumrepos/vscode\nenabled=1\n")
    repos = {r["label"]: r["kind"] for r in sources.rpm_sources(str(tmp_path))}
    assert repos == {"mirrors.fedoraproject.org": "distro", "packages.microsoft.com": "other"}


def test_flatpak_snap_and_appimages(tmp_path):
    write(tmp_path / "var/lib/flatpak/repo/config",
          '[core]\nmode=bare-user\n\n[remote "flathub"]\nurl=https://dl.flathub.org/repo/\ngpg-verify=true\n')
    (tmp_path / "var/lib/flatpak/app/org.gimp.GIMP").mkdir(parents=True)
    (tmp_path / "var/lib/flatpak/runtime/org.gnome.Platform").mkdir(parents=True)
    for name in ("firefox", "core22", "bin"):
        (tmp_path / "snap" / name).mkdir(parents=True)
    (tmp_path / "snap/firefox/current").mkdir()
    (tmp_path / "snap/core22/current").mkdir()
    write(tmp_path / "home/Applications/Some-App-1.2.AppImage", "x")
    write(tmp_path / "home/.config/user-dirs.dirs", 'XDG_DOWNLOAD_DIR="$HOME/Descargas"\n')
    write(tmp_path / "home/Descargas/Other.appimage", "x")
    write(tmp_path / "home/Descargas/notes.txt", "x")
    assert sources.flatpak_remotes(str(tmp_path / "var/lib/flatpak"), "system") == [
        {"name": "flathub", "host": "dl.flathub.org", "scope": "system"}]
    assert sources._flatpaks(str(tmp_path / "var/lib/flatpak")) == ([{"name": "org.gimp.GIMP", "detail": ""}], 1)
    assert sorted(s["name"] for s in sources._snaps(str(tmp_path))) == ["core22", "firefox"]
    assert sorted(a["name"] for a in sources.appimages(str(tmp_path / "home"))) == ["Other.appimage",
                                                                                   "Some-App-1.2.AppImage"]


def test_pacman_names(tmp_path):
    (tmp_path / "var/lib/pacman/local/firefox-133.0-1").mkdir(parents=True)
    (tmp_path / "var/lib/pacman/local/lib32-gcc-libs-14.2.1-1").mkdir(parents=True)
    assert sources.packages(str(tmp_path)) == ("pacman", {"firefox", "lib32-gcc-libs"})


@pytest.mark.parametrize("lang", texts.LANGUAGES)
def test_tells_the_sample(lang):
    told = sources.tell(sample.look(), lang)
    ids = [s["id"] for s in told["sections"]]
    assert ids == ["store", "machine", "user", "steam", "winget"]  # empty groups are left out
    assert told["headline"] == texts.t(lang, "sources.headline.places", n="29", k="4")
    assert next(s for s in told["sections"] if s["id"] == "machine")["fold"]
    assert all(s["meaning"] for s in told["sections"]) and told["links"] == ["outdated", "unused"]
    json.dumps(told)


def test_texts_match():
    en, es = (json.loads((texts.DATA / "texts" / lang / "sources.json").read_text("utf-8")) for lang in ("en", "es"))
    assert en.keys() == es.keys() and all(k.startswith("sources.") for k in en)
