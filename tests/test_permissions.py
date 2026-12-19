"""Tests for the Linux permissions screen."""
import os
import sys

import pytest

from pcscopio import permissions, texts
from tools.sample import permissions as sample

LINUX_ONLY = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="reads real Linux permissions")


def ask(text, lang="en"):
    return permissions.tell(permissions.look(text), lang)


@pytest.mark.parametrize("text, mode", [
    ("755", 0o755), ("0644", 0o644), ("4755", 0o4755), ("rwxr-xr-x", 0o755), ("-rw-r--r--", 0o644),
    ("drwxrwxrwt", 0o1777), ("-rwsr-xr-x.", 0o4755), ("-rwSr--r--+", 0o4644),
    ("-w-------", 0o200), ("600 id_rsa", 0o600)])
def test_numbers_and_letters(text, mode):
    data = permissions.look(text)
    assert data["kind"] == "mode" and data["item"]["mode"] == mode


def test_the_same_number_means_different_things_for_files_and_folders():
    file, folder = ask("755")["cards"]
    assert "run it" in file["people"][2]["can"] and "go in" in folder["people"][2]["can"]
    assert (file["number"], file["letters"]) == ("755", "rwxr-xr-x")


@pytest.mark.parametrize("text, level", [
    ("644", "ok"), ("777", "critical"), ("1777", "ok"), ("4755", "warning"), ("000", "ok"), ("drwxrwxrwx", "critical"),
    ("lrwxrwxrwx", "ok"), ("crw-rw-rw-", "ok"), ("644 id_rsa", "critical"), ("640 id_rsa", "warning"),
    ("600 id_rsa", "ok"), ("644 fullchain.pem", "ok"), ("644 .env", "warning"), ("4755 passwd", "ok"),
    ("4755 /home/x/passwd", "warning")])
def test_how_serious_it_is(text, level):
    assert ask(text)["level"] == level


@pytest.mark.parametrize("line, name, target", [
    ("-rw-r--r-- 1 alex web 1679 Dec 17 10:30 my notes.txt", "my notes.txt", ""),
    ("-rw-r--r--  1 alex web 1.6K dic 17  2025 'a b'", "a b", ""),
    ("drwxr-xr-x. 2 alex web 4096 2026-12-17 10:30 2025 photos", "2025 photos", ""),
    ("lrwxrwxrwx 1 root root 7 Dec 17 10:30 bin -> usr/bin", "bin", "usr/bin"),
    ("crw-rw-rw- 1 root root 1, 3 Dec 17 10:30 null", "null", "")])
def test_ls_lines(line, name, target):
    item = permissions.look(line)["items"][0]
    assert (item["name"], item["target"]) == (name, target)


def test_several_lines_put_the_worst_first():
    told = ask("total 8\ndrwxr-xr-x 2 alex alex 4096 Dec 17 10:30 web\n"
               "-rw-rw-rw- 1 alex alex 12 Dec 17 10:30 it's\n-rw-r--r-- 1 alex alex 12 Dec 17 10:30 b")
    assert told["headline"].startswith("1 of these 3")
    assert told["cards"][0]["fix"]["command"] == "chmod o-w 'it'\"'\"'s'"


def test_a_huge_paste_is_cut():
    data = permissions.look("-rw-r--r-- 1 alex alex 12 Dec 17 10:30 f\n" * 900)
    assert len(data["items"]) == permissions.MAX_LINES and data["more"]
    assert permissions.look("7" * 10**6)["kind"] == "unknown"


def test_chmod():
    told = ask("sudo chmod -R 777 web")
    assert told["level"] == "critical" and told["fixes"][0]["command"] == "chmod -R u=rwX,go=rX web"
    assert ask("chmod -R 644 web")["fixes"][0]["command"] == "chmod -R u=rwX,go=rX web"
    assert ask("chmod 755 web")["level"] == "ok" and not ask("chmod 755 web")["fixes"]
    data = permissions.look("chmod u+x,go-w script.sh")
    assert data["changes"] == [{"who": "u", "op": "+", "what": "x"}, {"who": "go", "op": "-", "what": "w"}]
    assert permissions.look("chmod -x a")["changes"] == [{"who": "", "op": "-", "what": "x"}]
    assert ask("chmod o+w a")["level"] == "critical" and ask("chmod +x a")["level"] == "ok"
    assert "more than one" in " ".join(ask("chmod 755 a && rm b")["detail"])


@pytest.mark.parametrize("text", ["chmod -R 755 /", "sudo chown -R alex:alex /etc/", "chgrp -R web /usr/*"])
def test_commands_that_break_linux(text):
    assert ask(text)["level"] == "critical" and "Don't run it" in ask(text)["headline"]


def test_chown():
    data = permissions.look("chown alex:web a b")
    assert (data["owner"], data["group"], data["targets"]) == ("alex", "web", ["a", "b"])
    assert permissions.look("chown :web a")["owner"] == "" and permissions.look("chgrp web a")["group"] == "web"


@pytest.mark.parametrize("text, reason", [
    ("789", "number"), ("chmod 999 a", "chmod"), ("chmod", "incomplete"), ("hello there", "other"), ("a\nb", "lines"),
    ("chmod --reference=a b", "reference"), ("ls -l", "ls"), ("chmod 'a", "chmod")])
def test_says_when_it_does_not_understand(text, reason):
    assert permissions.look(text) == {"kind": "unknown", "reason": reason}


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_on_windows_it_says_it_cannot_look():
    assert ask("C:\\Users")["kind"] == "not_here"
    assert ask("/var/www")["fixes"][0]["command"] == "ls -ld /var/www"


def test_texts_are_complete():
    """Both languages have the same texts, and every number can be explained."""
    everything = texts.texts("en")
    own = {k for k in everything if k.startswith("permissions.")}
    assert own == {k for k in texts.texts("es") if k.startswith("permissions.")}
    for mode in range(0o7777 + 1):
        for lang in texts.LANGUAGES:
            assert all(c["headline"] and c["notes"] is not None for c in ask(f"{mode:03o}", lang)["cards"])
    for number in permissions.USUAL:
        assert "permissions.usual." + number in own


def test_sample_shows_something_to_look_at(capsys):
    for lang in texts.LANGUAGES:
        told = permissions.tell(sample.look(), lang)
        assert told["level"] == "critical" and len(told["steps"]) == 4
        assert "/srv/web/photos" in told["detail"][0]
        permissions.show(told, lang, False)
    assert "{" not in capsys.readouterr().out


# ---------- real files ----------

@LINUX_ONLY
def test_own_file(tmp_path):
    file = tmp_path / "a b.txt"
    file.write_text("x")
    file.chmod(0o400)
    told = ask(str(file))
    if os.geteuid():
        assert "not change it" in told["headline"] and told["fixes"][0]["command"].startswith("chmod u+w '")
    assert {a["what"]: a["ok"] for a in told["answers"]}["Delete or rename it"]


@LINUX_ONLY
@pytest.mark.skipif(sys.platform == "win32" or not hasattr(os, "geteuid") or os.geteuid() == 0, reason="root passes")
def test_a_folder_above_blocks(tmp_path):
    folder = tmp_path / "closed"
    folder.mkdir()
    (folder / "a").write_text("x")
    folder.chmod(0o600)
    told = ask(str(folder / "a"))
    folder.chmod(0o700)
    assert told["headline"] == f"You can't get there: “{folder}” stops you"
    assert told["fixes"][0]["command"] == f"chmod u+x {folder}"


@LINUX_ONLY
def test_links(tmp_path):
    (tmp_path / "real").write_text("x")
    (tmp_path / "link").symlink_to("real")
    (tmp_path / "broken").symlink_to("nothing")
    (tmp_path / "x").symlink_to("y")
    (tmp_path / "y").symlink_to("x")
    data = permissions.look(str(tmp_path / "link"))
    assert data["steps"][-1]["path"] == str(tmp_path / "real") and not data["problem"]
    assert permissions.look(str(tmp_path / "broken"))["problem"] == "broken_link"
    assert permissions.look(str(tmp_path / "x"))["problem"] == "loop"
    assert permissions.look(str(tmp_path / "none"))["problem"] == "missing"
    assert permissions.look(str(tmp_path / "real" / "a"))["problem"] == "not_folder"
    assert permissions.look("/" + "a" * 5000)["problem"] == "too_long"


@LINUX_ONLY
def test_system_files():
    assert ask("/tmp")["cards"][0]["number"] == "1777"
    assert ask("/usr/bin/passwd")["cards"][0]["level"] == "ok"
    if os.geteuid():
        shadow = ask("/etc/shadow")
        assert "can't read it" in shadow["headline"] and not shadow["fixes"][0]["command"]
