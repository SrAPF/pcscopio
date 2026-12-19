"""Tests of "What grew"."""
import json
import os
import time

import pytest

from pcscopio import grown, texts
from tools.sample import grown as sample

MB = 2**20
TEXTS = texts.DATA / "texts"


def write(path, size, days_ago=0):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as file:
        file.write(bytes(size))  # really written: Linux counts the space a file takes, and an empty one takes none
    when = time.time() - days_ago * 86400
    os.utime(path, (when, when))


def test_adds_up_recent_files_by_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(grown, "MINIMUM", MB)
    # Files made now count as made a day "before" the moment asked for (days=-1); changed in the future, after it.
    write(tmp_path / "Videos" / "trip.mp4", 5 * MB, days_ago=-3)
    write(tmp_path / "Videos" / "old.mp4", 50 * MB)                     # old: not counted
    write(tmp_path / "Games" / "save" / "a.dat", 3 * MB, days_ago=-2)
    write(tmp_path / "Games" / "save" / "deep" / "b.dat", MB // 2, days_ago=-2)  # too small for its own line
    write(tmp_path / "Notes" / "small.txt", 1000, days_ago=-2)
    data = grown.look([str(tmp_path)], days=-1)
    rows = {os.path.relpath(r["path"], tmp_path): r for r in data["rows"]}
    assert set(rows) == {"Videos", os.path.join("Games", "save")}
    assert rows["Videos"]["size"] == 5 * MB and rows["Videos"]["biggest"]["name"] == "trip.mp4"
    assert rows[os.path.join("Games", "save")]["size"] >= 3 * MB
    assert data["recent_files"] == 4 and not data["stopped"]
    assert grown.open_folder("C:\\Windows" if os.name == "nt" else "/etc") is False  # not in the answer


def test_whats_left_in_a_folder_gets_its_own_line(tmp_path, monkeypatch):
    monkeypatch.setattr(grown, "MINIMUM", MB)
    write(tmp_path / "Work" / "a" / "1.bin", 2 * MB)
    for i in range(4):
        write(tmp_path / "Work" / f"b{i}" / "x.bin", MB // 2)
    rows = grown.look([str(tmp_path)])["rows"]
    shown = sorted((os.path.relpath(r["path"], tmp_path), r["rest"]) for r in rows)
    assert shown == [("Work", True), (os.path.join("Work", "a"), False)]


def test_never_follows_links(tmp_path, monkeypatch):
    monkeypatch.setattr(grown, "MINIMUM", MB)
    write(tmp_path / "elsewhere" / "big.bin", 4 * MB)
    (tmp_path / "home").mkdir()
    try:
        os.symlink(tmp_path / "elsewhere", tmp_path / "home" / "link", target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("this system doesn't let us make links")
    assert grown.look([str(tmp_path / "home")])["rows"] == []


def test_stops_on_time(tmp_path):
    for i in range(30):
        write(tmp_path / f"f{i}" / "a.bin", 10)
    data = grown.look([str(tmp_path)], limit=-1)
    assert data["stopped"]
    told = grown.tell(data, "en")
    assert told["stopped"] and told["notes"][0].startswith("I stopped")


@pytest.mark.parametrize("lang", ["en", "es"])
def test_sample_in_words(lang):
    told = grown.tell(sample.look(), lang)
    assert told["found"] and len(told["rows"]) == 10
    assert all(r["what"] and r["can"] and r["size_text"] for r in told["rows"])
    json.dumps(told)


def test_texts_match():
    en = json.loads((TEXTS / "en" / "grown.json").read_text("utf-8"))
    es = json.loads((TEXTS / "es" / "grown.json").read_text("utf-8"))
    assert en.keys() == es.keys() and all(k.startswith("grown.") for k in en)
    assert not any("\u2014" in v for v in [*en.values(), *es.values()])


def test_console(capsys):
    grown.show(grown.tell(sample.look(), "en"), "en", True)
    assert "Downloads" in capsys.readouterr().out
