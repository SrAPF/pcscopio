"""Tests of "Why won't it print?"."""
import copy
import json
import time

import pytest

from pcscopio import printer, texts
from pcscopio.monitor import WINDOWS
from tools.sample import printer as sample


def told(change=None, lang="en"):
    data = copy.deepcopy(sample.look())
    if change:
        change(data)
    return printer.tell(data, lang)


def test_the_sample_finds_the_stuck_document():
    result = told()
    assert result["headline"] == "A document is stuck in the queue of Canon TS5100 series"
    canon = result["printers"][0]
    assert canon["default"] and [j["level"] for j in canon["jobs"]] == ["warning", "ok"]
    assert any(c["title"] == "Printing on Brother HL-L2350DW is paused" for c in result["checks"])


@pytest.mark.parametrize("problems, level, title", [
    (["offline"], "critical", "Canon TS5100 series is offline"),
    (["paper_out"], "critical", "Canon TS5100 series is out of paper"),
    (["offline_by_user"], "warning", "Canon TS5100 series is set to “Use printer offline”"),
    (["toner_low"], "warning", "A document is stuck in the queue of Canon TS5100 series"),
])
def test_reports_what_the_printer_says(problems, level, title):
    result = told(lambda d: d["printers"][0].update(problems=problems))
    assert result["printers"][0]["level"] == level and result["checks"][0]["title"] == title


def test_a_default_printer_that_makes_files():
    def pdf(data):
        data["default"] = "Microsoft Print to PDF"
        for p in data["printers"]:
            p["default"], p["jobs"], p["problems"] = p["name"] == data["default"], [], []
    result = told(pdf)
    assert result["headline"] == "Your default printer doesn't print on paper"


def test_nothing_without_the_spooler():
    result = told(lambda d: d.update(service="stopped", printers=[], default=None))
    assert result["level"] == "critical" and "stopped" in result["headline"]


def test_counts_several_stuck_documents():
    old = time.time() - 3600
    result = told(lambda d: d["printers"][0].update(jobs=[printer._job("a", "alex", old, False, False)] * 3,
                                                    waiting=3))
    assert result["headline"] == "3 documents are stuck in the queue of Canon TS5100 series"
    assert "1 hour" in result["checks"][0]["detail"]


def test_reads_lpstat():
    text = "printer HP is idle.  enabled since Thu 18 Dec\nprinter Old disabled since Mon -\n\treason unknown\n"
    assert list(printer._printers_from(text)) == [("HP", "enabled"), ("Old", "disabled")]


def test_both_languages_have_the_same_keys():
    en = {k for k in texts.texts("en") if k.startswith("printer.")}
    assert en == {k for k in texts.texts("es") if k.startswith("printer.")}


def test_the_sample_has_the_shape_of_the_real_thing():
    real, made_up = printer.look(), sample.look()
    assert set(real) == set(made_up)
    for p in real["printers"] + made_up["printers"]:
        assert set(p) == set(printer._printer(""))
    for lang in texts.LANGUAGES:
        json.dumps(printer.tell(made_up, lang))


def test_reads_this_computer_without_failing(capsys):
    data = printer.look()
    for lang in texts.LANGUAGES:
        printer.show(printer.tell(data, lang), lang, True)
    assert capsys.readouterr().out


@pytest.mark.skipif(not WINDOWS, reason="the print spooler of Windows")
def test_sees_the_printers_windows_always_has():
    data = printer.look()
    assert data["service"] != "running" or data["printers"]
