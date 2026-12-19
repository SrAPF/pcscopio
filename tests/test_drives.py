"""Tests of "Network drives"."""
import json
import os
import re
import threading
import time

from pcscopio import drives, texts
from tools.sample import drives as sample


def test_explains_dead_and_remembered_drives():
    told = drives.tell(sample.look(), "en")
    assert told["headline"] == "S: (\\\\OLD-OFFICE-PC\\scans) doesn't answer" and told["level"] == "warning"
    levels = {x["name"][:2]: (x["level"], x["state"]) for x in told["drives"]}
    assert levels == {"M:": ("ok", "yes"), "P:": ("ok", "yes"), "S:": ("warning", "no"),
                      "W:": ("unknown", "remembered")}
    dead = next(x for x in told["drives"] if x["state"] == "no")
    assert "net use S: /delete" in dead["detail"]
    assert "412 GB free" in told["drives"][0]["facts"] and "user alex" in told["drives"][0]["facts"]
    assert any("Offline Files" in n for n in told["notes"])


def test_nothing_at_all():
    told = drives.tell({"system": "linux", "drives": [], "shortcuts": [], "offline": None}, "es")
    assert told["headline"] == "Este ordenador no tiene unidades de red"


def test_a_drive_that_hangs_never_holds_the_screen():
    release = threading.Event()

    def hangs(target):
        release.wait(30)
        return "yes", 1, 2

    started = time.monotonic()
    found = drives._check([dict(state="connected", target="hang-test", answers="")], hangs)
    assert time.monotonic() - started < drives.LIMIT + 1 and found[0]["answers"] == "no"
    drives._answers.pop("hang-test", None)
    again = drives._check([dict(state="connected", target="hang-test", answers="")], hangs)
    assert again[0]["answers"] == "no"  # still busy: it doesn't ask a second time
    release.set()


def test_reads_linux_without_showing_passwords(tmp_path, monkeypatch):
    mounts, fstab, gvfs = tmp_path / "mounts", tmp_path / "fstab", tmp_path / "gvfs"
    share = tmp_path / "share"
    share.mkdir()
    mounts.write_text(f"//nas/docs {share} cifs rw,username=alex 0 0\n"
                      "proc /proc proc rw 0 0\n"
                      "systemd-1 /mnt/auto autofs rw 0 0\n"
                      "https://alex:secret1@dav.example.com/files /mnt/dav fuse rw 0 0\n")
    fstab.write_text(f"//nas/docs {share} cifs credentials=/root/.nas,uid=1000 0 0\n"
                     "nas:/backup /mnt/backup nfs defaults 0 0\n"
                     "//old/share /mnt/old cifs username=alex,password=secret2 0 0\n"
                     "//nas/auto /mnt/auto cifs credentials=/root/.nas,x-systemd.automount 0 0\n"
                     "# //nas/commented /mnt/x cifs defaults 0 0\n")
    listdir = os.listdir  # Windows doesn't allow ":" in names, so the gvfs folder is made up
    names = ["smb-share:server=nas.local,share=music,user=alex", "mtp:host=Phone"]
    monkeypatch.setattr(drives.os, "listdir", lambda path: names if path == str(gvfs) else listdir(path))
    data = drives._linux(str(mounts), str(fstab), str(gvfs))
    found = {re.split(r"[\\/]", d["where"])[-1]: d for d in data["drives"]}
    assert found["share"]["credentials"] == "file"
    assert found["share"]["answers"] == ("yes" if hasattr(os, "statvfs") else "no")
    assert found["dav"]["kind"] == "webdav" and "secret1" not in found["dav"]["path"]
    assert found["backup"]["state"] == "unmounted" and found["auto"]["state"] == "automount"
    assert found["old"]["credentials"] == "fstab"
    assert found["smb-share:server=nas.local,share=music,user=alex"]["path"] == "smb://nas.local/music"
    assert len(found) == 6
    told = drives.tell(data, "en")
    text = json.dumps(told)
    assert "secret1" not in text and "secret2" not in text
    assert told["findings"][0]["title"] == "The password of /mnt/old is written in /etc/fstab"


def test_reads_network_shortcuts(tmp_path):
    folder = tmp_path / "Home NAS"
    folder.mkdir()
    (folder / "target.lnk").write_bytes(b"L\x00\x00\x00junk" + "\\\\nas\\home".encode("utf-16-le") + b"\x00\x00")
    (tmp_path / "Bare").mkdir()
    assert drives._shortcuts(str(tmp_path)) == [{"name": "Bare", "target": ""},
                                                {"name": "Home NAS", "target": "\\\\nas\\home"}]


def test_the_sample_has_the_shape_of_the_real_thing():
    data, real = sample.look(), drives.look()
    assert set(data) == set(real)
    for d in data["drives"] + real["drives"]:
        assert set(d) == set(sample.look()["drives"][0])
    json.dumps(drives.tell(data, "es"))


def test_both_languages_have_the_same_keys():
    en = {k for k in texts.texts("en") if k.startswith("drives.")}
    assert en == {k for k in texts.texts("es") if k.startswith("drives.")}


def test_reads_this_computer_without_failing(capsys):
    data = drives.look()
    for lang in texts.LANGUAGES:
        drives.show(drives.tell(data, lang), lang, True)
    assert capsys.readouterr().out
