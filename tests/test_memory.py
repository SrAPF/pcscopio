"""Tests of the memory screen."""
import copy
import json
import pathlib
import re

import psutil
import pytest

from pcscopio import memory, texts
from pcscopio.monitor import Monitor
from tools.sample import memory as sample

ROOT = pathlib.Path(__file__).parent.parent
GB = 2**30


@pytest.fixture
def data():
    return copy.deepcopy(sample.look())


def _pieces(data, lang="en"):
    return {p["id"]: p for p in memory.tell(data, lang)["pieces"]}


def _adds_up(data):
    told = memory.tell(data, "en")
    assert sum(p["squares"] for p in told["pieces"]) == memory.SQUARES
    assert abs(sum(p["bytes"] for p in told["pieces"]) - data["total"]) < len(told["pieces"]) * 2**20
    assert all(p["bytes"] > 0 for p in told["pieces"])
    return told


def test_the_real_memory_adds_up():
    monitor = Monitor()
    data = memory.look(monitor)
    assert data.keys() == sample.look().keys()
    assert data["total"] == psutil.virtual_memory().total
    assert data["free"] is not None and 0 <= data["free"] < data["total"]
    assert 0 < data["kernel"] < data["total"]
    for lang in texts.LANGUAGES:
        json.dumps(memory.tell(data, lang))
    _adds_up(data)


def test_pieces_of_the_sample(data):
    _adds_up(data)
    pieces = _pieces(data)
    assert pieces["/firefox"]["program"] == "firefox" and pieces["/firefox"]["name"] == "Firefox"
    assert pieces["compressed"]["bytes"] == 320 * 2**20 and "/memcompression" not in pieces
    assert pieces["cache"]["bytes"] + pieces["free"]["bytes"] == data["available"]
    assert pieces["kernel"]["bytes"] == data["kernel"]


def test_programs_measured_above_what_is_in_use_still_add_up(data):
    for g in data["groups"]:
        g["memory"] *= 2
    _adds_up(data)
    assert "shared" not in _pieces(data)


def test_when_empty_memory_is_not_known(data):
    data["free"] = None
    _adds_up(data)
    assert _pieces(data)["available"]["bytes"] == data["available"]


def test_headline_follows_the_status_screen(data):
    assert memory.tell(data, "en")["level"] == "ok"
    data["percent"] = 80
    assert memory.tell(data, "en")["level"] == "warning"
    data["percent"] = 95
    assert "almost full" in memory.tell(data, "en")["headline"]


@pytest.mark.parametrize("total, used, percent, key, level", [
    (0, 0, 50, "none", "ok"), (8, 0.1, 95, "idle", "ok"), (8, 5, 50, "some", "ok"), (8, 5, 92, "heavy", "warning")])
def test_page_file(data, total, used, percent, key, level):
    data["percent"], data["swap"] = percent, {"total": total * GB, "used": used * GB}
    swap = memory.tell(data, "en")["swap"]
    assert swap["level"] == level
    assert swap["title"] == texts.t("en", "memory.swap_" + key, name="page file")
    data["swap"] = None
    assert memory.tell(data, "en")["swap"] is None


def test_linux_figures(tmp_path):
    file = tmp_path / "meminfo"
    file.write_text("MemTotal: 8000 kB\nMemFree: 1000 kB\nSUnreclaim: 300 kB\nPageTables: 50 kB\nHugePages_Free: 0\n")
    found = memory._linux(file)
    assert found["free"] == 1000 * 1024 and found["kernel"] == 350 * 1024
    assert memory._linux(tmp_path / "missing")["free"] is None


def test_every_text_exists_and_is_used():
    page = (ROOT / "pcscopio" / "web" / "memory.js").read_text("utf-8")
    for key in re.findall(r't\("([\w.]+)"', page):
        assert key in texts.texts("en"), key


def test_console(data, capsys):
    for lang in texts.LANGUAGES:
        memory.show(memory.tell(data, lang), lang, False)
        assert "Firefox" in capsys.readouterr().out
