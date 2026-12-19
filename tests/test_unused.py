"""Tests of "Programs you don't use"."""
import gzip
import os
import time

import pytest

from pcscopio import texts, unused
from tools.sample import unused as sample

DAY = 86400


@pytest.mark.parametrize("a, b, same", [
    ("Oracle VirtualBox", "Oracle VirtualBox 7.2.24", True),
    ("Notepad++", "Notepad++ (64-bit x64)", True),
    ("VLC media player", "VLC media player", True),
    ("Git", "GitHub Desktop", False),
    ("Zoom", "Zoom Workplace", True),
    ("Steam", "Steamworks Common Redistributables", False),
])
def test_names(a, b, same):
    assert unused._same_name(a, b) is same


@pytest.mark.parametrize("name, part", [
    ("Microsoft Visual C++ 2015-2022 Redistributable (x64)", True), ("NVIDIA Controlador de gráficos 621.01", True),
    ("Microsoft Windows Desktop Runtime - 9.0.23 (x86)", True), ("Realtek Audio Driver", True),
    ("Blender", False), ("Unreal Engine", False), ("VLC media player", False),
])
def test_leaves_out_pieces_nobody_opens(name, part):
    assert bool(unused.PARTS.search(name)) is part


def test_reads_steam_files():
    text = '"AppState"\n{\n\t"appid"\t\t"620"\n\t"name"\t\t"Portal 2"\n\t"LastPlayed"\t\t"1700000000"\n' \
           '\t"InstalledDepots"\n\t{\n\t\t"621"\n\t\t{\n\t\t\t"size"\t\t"1"\n\t\t}\n\t}\n}\n'
    app = unused.read_vdf(text)["AppState"]
    assert app["name"] == "Portal 2" and app["LastPlayed"] == "1700000000" and app["InstalledDepots"]["621"]["size"] == "1"


def test_sorts_programs_into_sections():
    told = unused.tell(sample.look(), "en")
    sections = {s["id"]: [p["name"] for p in s["programs"]] for s in told["sections"]}
    assert sections["unused"][0] == "Red Dead Redemption 2"
    assert "Mozilla Firefox" in sections["used"] and "Portal 2" in sections["used"]
    assert sections["unknown"] == ["CCleaner", "HP Smart Setup"]
    assert "Steam" in next(p["how"] for s in told["sections"] for p in s["programs"] if p["name"] == "Portal 2")


@pytest.mark.parametrize("lang", texts.LANGUAGES)
def test_never_calls_a_recent_install_unused(lang):
    now = time.time()
    data = {"system": "linux", "programs": [unused._program("package", "gimp", package="gimp", installed=now - DAY)],
            "parts": 0, "since": None, "store": False, "manager": "apt", "atime": True, "checked": now}
    told = unused.tell(data, lang)
    assert [s["id"] for s in told["sections"]] == ["used"]
    assert "gimp" in told["sections"][0]["programs"][0]["how"]


def test_linux_packages(tmp_path):
    root = tmp_path
    (root / "var/lib/dpkg/info").mkdir(parents=True)
    (root / "var/lib/apt").mkdir(parents=True)
    (root / "var/log/installer").mkdir(parents=True)
    (root / "usr/bin").mkdir(parents=True)
    (root / "var/lib/dpkg/status").write_text(
        "Package: gimp\nStatus: install ok installed\nPriority: optional\nSection: graphics\nInstalled-Size: 20000\n"
        "Architecture: amd64\n\n"
        "Package: libfoo1\nStatus: install ok installed\nPriority: optional\nSection: libs\nInstalled-Size: 10\n\n"
        "Package: nano\nStatus: install ok installed\nPriority: optional\nSection: editors\nInstalled-Size: 800\n\n"
        "Package: helperlib\nStatus: install ok installed\nPriority: optional\nSection: utils\nInstalled-Size: 5\n",
        encoding="utf-8")
    (root / "var/lib/apt/extended_states").write_text("Package: helperlib\nAuto-Installed: 1\n", encoding="utf-8")
    with gzip.open(root / "var/log/installer/initial-status.gz", "wt") as f:
        f.write("Package: nano\nStatus: install ok installed\n")
    (root / "var/lib/dpkg/info/gimp.list").write_text("/.\n/usr\n/usr/bin\n/usr/bin/gimp\n", encoding="utf-8")
    (root / "var/lib/dpkg/info/libfoo1.list").write_text("/usr/lib/libfoo.so.1\n", encoding="utf-8")
    (root / "usr/bin/gimp").write_bytes(b"x")
    programs, parts = unused._dpkg(str(root))
    assert [p["name"] for p in programs] == ["gimp"] and programs[0]["size"] == 20000 * 1024 and parts == 1
    old = time.time() - 200 * DAY
    os.utime(root / "usr/bin/gimp", (old, old))
    used, untouched = unused._last_access(str(root), programs[0]["files"])
    # Changing the times counts as a change, so the file looks untouched since now.
    assert used is None and untouched


@pytest.mark.skipif(not unused.WINDOWS, reason="Windows only")
def test_looks_at_this_computer():
    data = unused.look()
    told = unused.tell(data, "es")
    assert told["headline"] and told["notes"]
    for p in data["programs"]:
        assert p["name"] and not unused.PARTS.search(p["name"])
