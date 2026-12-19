"""Tests for "Explain this error". Everything here is text to read: nothing is run."""
import json
import random
import string
import sys
import time

import pytest

from pcscopio import error
from pcscopio.texts import DATA, LANGUAGES, texts
from tools.sample import error as sample

FILES = sorted(f for f in (DATA / "errors").glob("*.json") if f.stem != "parts")


def found(text):
    return [(f["entry"], f["kind"]) for f in error.look(text)["findings"]]


def first(text):
    findings = error.look(text)["findings"]
    return findings[0]["entry"] if findings else None


# ---------- the lists ----------

def test_every_entry_is_complete_and_unique():
    ids, codes, names = set(), set(), set()
    for file in FILES:
        for entry in json.loads(file.read_text("utf-8")):
            where = f"{file.stem}:{entry.get('id')}"
            assert set(entry) <= {"id", "codes", "names", "phrases", "title", "what", "steps"}, where
            assert entry["id"] not in ids, where
            ids.add(entry["id"])
            assert entry.get("codes") or entry.get("names") or entry.get("phrases"), where
            for lang in LANGUAGES:
                assert entry["title"][lang].strip() and entry["what"][lang].strip(), where
                assert entry["steps"][lang] and all(s.strip() for s in entry["steps"][lang]), where
                assert len(entry["steps"][lang]) == len(entry["steps"]["en"]), where
                assert "—" not in entry["what"][lang] + entry["title"][lang] + "".join(entry["steps"][lang]), where
            for code in entry.get("codes", ()):
                key = error._key(code)
                assert key not in codes, (where, code)
                assert key.startswith("0x") or key.split(":")[0] in ("win32", "http", "exit"), (where, code)
                codes.add(key)
            for name in entry.get("names", ()):
                assert name.lower() not in names, (where, name)
                names.add(name.lower())
    assert len(ids) >= 150


def test_texts_and_file_labels_exist():
    assert set(texts("en")) == set(texts("es"))
    for file in FILES:
        assert "error.from." + file.stem in texts("en")


# ---------- recognising codes ----------

@pytest.mark.parametrize("text, entry", [
    ("0x80070005", "win_access_denied"), ("80070005", "win_access_denied"), ("-2147024891", "win_access_denied"),
    ("Error 0x80070005: Access is denied.", "win_access_denied"),
    ("[WinError 5] Access is denied", "win_access_denied"),
    ("error 5", "win_access_denied"), ("código de error 1603", "msi_1603"), ("Error 1603", "msi_1603"),
    ("1618", "msi_1618"), ("0x80070643", "wu_0x80070643"), ("0x800f081f", "wu_source_missing"),
    ("0x80070422", "wu_0x80070422"), ("0x80073712", "wu_component_store"), ("0xC0000005", "crash_access_violation"),
    ("exit code -1073741819", "crash_access_violation"), ("-1073741819", "crash_access_violation"),
    ("0xc000007b", "crash_bad_image"),
    ("CRITICAL_PROCESS_DIED", "bsod_critical_process_died"), ("critical process died", "bsod_critical_process_died"),
    ("0x0000007E", "bsod_thread_exception"), ("Stop code: IRQL_NOT_LESS_OR_EQUAL", "bsod_irql"),
    ("404", "http_404"), ("HTTP Error 404: Not Found", "http_404"), ("503 Service Unavailable", "http_503"),
    ("error 500", "http_500"), ("0x80190194", "http_404"),
    ("DNS_PROBE_FINISHED_NXDOMAIN", "net_nxdomain"), ("net::ERR_CONNECTION_REFUSED", "net_refused"),
    ("cp: cannot create regular file 'x': Permission denied", "errno_eacces"),
    ("PermissionError: [Errno 13] Permission denied", "errno_eacces"), ("ENOENT", "errno_enoent"),
    ("write error: No space left on device", "errno_enospc"), ("bash: foo: command not found", "sh_not_found"),
    ("Segmentation fault (core dumped)", "sh_segfault"), ("exited with code 137", "sh_killed"),
    ("exit status 127", "sh_not_found"), ("make: *** [Makefile:3: all] Error 2", "exit_2"),
    ("error: externally-managed-environment", "py_externally_managed"),
    ("npm ERR! code EACCES", "npm_eacces"), ("fatal: not a git repository (or any of the parent directories): .git",
                                             "git_not_repo"),
    ("git@github.com: Permission denied (publickey).", "git_publickey"),
    ("[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: unable to get local issuer certificate",
     "ssl_verify_failed"),
    ("Error: listen EADDRINUSE: address already in use :::3000", "errno_eaddrinuse"),
    ("errno: -4058", "errno_enoent"),
    ("'python' is not recognized as an internal or external command", "win_not_recognized"),
    ("El sistema no puede encontrar el archivo especificado", "win_file_not_found"),
])
def test_recognises(text, entry):
    assert first(text) == entry, found(text)


def test_the_longest_match_wins():
    assert found("Permission denied (publickey)") == [("git_publickey", "text")]


def test_the_same_error_twice_is_told_once_by_its_code():
    findings = error.look("[WinError 5] Access is denied: 'C:\\x'")["findings"]
    assert len(findings) == 1 and findings[0]["kind"] == "win32"


def test_several_errors_in_one_paste_in_order():
    text = "Error 0x80070643\nnpm ERR! code ELIFECYCLE\nSegmentation fault"
    assert [e for e, _ in found(text)] == ["wu_0x80070643", "npm_lifecycle", "sh_segfault"]


@pytest.mark.parametrize("text", [
    "The meeting is at 10:30 in room 404b", "commit 80a1b2c3d4e5f60718293a4b5c6d7e8f90a1b2c3",
    "{8e3f1a2b-1c2d-4e5f-8a9b-0c1d2e3f4a5b}", "I have 2147483648 reasons", "the skilled worker", "0x1 0xff",
])
def test_does_not_see_errors_in_ordinary_text(text):
    assert found(text) == []


def test_unknown_codes_are_explained_by_their_parts():
    told = error.tell(error.look("0x8024ABCD"), "en")
    finding = told["findings"][0]
    assert not finding["known"] and finding["title"] == "I don't know this one"
    assert "Windows Update" in finding["parts"][0]
    assert told["headline"] == "I found a code, but I don't know it"


def test_exit_codes_above_128_name_the_signal():
    parts = error.tell(error.look("exit code 137"), "es")["findings"][0]["parts"]
    assert any("SIGKILL" in p for p in parts)


@pytest.mark.skipif(sys.platform != "win32", reason="the official text comes from Windows")
def test_windows_gives_its_official_text():
    said = error.windows_says(0x80070005)
    assert said["en"] or said["local"]
    assert error.windows_says(0xC0000005)["en"] or error.windows_says(0xC0000005)["local"]
    told = error.tell(error.look("0x80070005"), "en")["findings"][0]
    assert told["official"].startswith("Windows calls it:")


def test_nothing_found_gives_tips():
    told = error.tell(error.look("hello there"), "es")
    assert told["headline"].startswith("No he encontrado") and len(told["tips"]) == 3


@pytest.mark.parametrize("lang", LANGUAGES)
def test_every_kind_can_be_told(lang):
    text = ("0x80070005 0x8024ABCD 0xC0000999 0x0000ABCD error 42 [Errno 13] exit code 255 HTTP 418 "
            "exit code 137 CRITICAL_PROCESS_DIED ENOENT")
    told = error.tell(error.look(text), lang)
    assert len(told["findings"]) >= 9
    assert error.tell(error.look(""), lang)["empty"]


# ---------- hostile text ----------

def test_hostile_text_is_fast_and_never_fails():
    rnd = random.Random(11)
    pieces = ["0x", "8007", "-21474", "error ", "exit code ", "[errno ", "killed", "permission denied", "_", " ",
              "\n", "\t", "İ", "\u200b", "0xffffffff", "9" * 30, "(", "[", "*** [", "http/1.1 ", "status code ",
              "a" * 50, "é", "\x00", "\ufeff", "ERR_", "—"]
    for _ in range(40):
        text = "".join(rnd.choice(pieces) for _ in range(rnd.randint(1, 3000)))[:20000]
        start = time.perf_counter()
        for lang in LANGUAGES:
            error.tell(error.look(text), lang)
        assert time.perf_counter() - start < 2, text[:80]
    for text in ("0x80070005 " * 2000, "killed" * 4000, "error 5\n" * 3000, "9" * 20000, "".join(
            rnd.choice(string.printable) for _ in range(20000)), "x" * 30000):
        start = time.perf_counter()
        data = error.look(text)
        error.tell(data, "en")
        assert time.perf_counter() - start < 2
        assert len(data["findings"]) <= error.MAX_FINDINGS


def test_a_long_paste_is_cut_and_says_so():
    told = error.tell(error.look("0x80070005 " + "x" * 25000), "en")
    assert told["cut"] and told["findings"]


# ---------- sample and console ----------

def test_the_sample_has_the_shape_of_look():
    data = sample.look()
    assert set(data) == set(error.look(sample.TEXT))
    assert [f["entry"] for f in data["findings"]] == ["wu_0x80070643", "errno_eacces"]
    error.tell(data, "en")


def test_console(capsys):
    error.show(error.tell(error.look("0x80070643 and Permission denied"), "en"), "en")
    out = capsys.readouterr().out
    assert "0x80070643" in out and "What you can do" in out
