"""Tests of "The PATH explained"."""
import json
import os

import pytest

from pcscopio import _path, path, texts
from tools.sample import path as sample


def part(folder, origin="system", **known):
    item = {"from": origin, "raw": folder, "folder": folder, "exists": True, "is_folder": True, "programs": 3,
            "libraries": 0, "known": "", "examples": ["a", "b", "c"], "description": "", "company": "", "catalog": "",
            "quotes": False, "spaces": False, "relative": False, "empty": False, "undefined": [], "others": "",
            "same_as": -1, "hides": []}
    item.update(known)
    return item


def tell(*parts, system="windows", lengths=None):
    data = {"system": system, "parts": list(parts), "lengths": lengths or {"system": 10, "user": 10, "total": 20}}
    return path.tell(data, "en")


def levels(told):
    return {f["title"]: f["level"] for f in told["problems"]}


def test_a_clean_path():
    told = tell(part("C:\\Windows\\system32", known="windows-commands"), part("C:\\Tools", "user"))
    assert told["headline"] == "Your PATH has 2 folders and looks fine"
    assert told["folders"][0]["name"] == "Windows commands" and told["folders"][1]["name"] == "Tools"


def test_problems_of_windows():
    told = tell(part("C:\\Gone", exists=False), part("C:\\Gone", same_as=0), part("%NOPE%\\bin", undefined=["NOPE"]),
                part('C:\\Quoted', raw='"C:\\Quoted"', quotes=True), part("", raw="", empty=True),
                lengths={"system": 2000, "user": 10, "total": 31000})
    found = levels(told)
    assert found["C:\\Gone doesn't exist"] == "warning"
    assert found["C:\\Gone is twice in the PATH"] == "info"
    assert found["%NOPE%\\bin uses %NOPE%, which isn't defined"] == "warning"
    assert found["C:\\Quoted is written with quotation marks"] == "warning"
    assert found["Entry 5 is empty"] == "info"
    assert any(level == "critical" and "close to the" in title for title, level in found.items())
    assert any("setx" in f["detail"] for f in told["problems"])
    assert told["problems"][0]["level"] == "critical"


def test_problems_of_linux():
    told = tell(part("/home/alex/bin", "process", others="anyone"), part("/usr/bin", "process"),
                part("/tmp/x", "process", others="anyone"), part("", "process", raw="", empty=True),
                part(".", "process", relative=True), system="linux")
    found = levels(told)
    assert found["Any user can put programs in /home/alex/bin"] == "critical"
    assert found["Any user can put programs in /tmp/x"] == "warning"
    assert found["Entry 4 is empty, which means “the folder you are in”"] == "critical"
    assert found[". is not a full path"] == "critical"


def test_hidden_commands_are_told_on_both_sides():
    told = tell(part("C:\\A", hides=[{"folder": 1, "commands": ["python"], "count": 1}]), part("C:\\B", "user"))
    first, second = told["folders"]
    assert "Hides 1 command of folder 2" in first["hides"][0]["text"]
    assert "Folder 1 (C:\\A) comes first" in second["hidden_by"][0]
    assert told["hiding"]


def test_every_known_folder_is_complete():
    for entry in path._known():
        assert set(entry["name"]) == set(entry["what"]) == {"en", "es"}, entry["id"]
        assert entry["folders"], entry["id"]


@pytest.mark.skipif(not _path.WINDOWS, reason="Windows folders")
def test_recognises_windows_folders():
    root = os.environ.get("SystemRoot", "C:\\Windows")
    assert path._which_folder(root + "\\System32") == "windows-commands"
    assert path._which_folder(os.path.expandvars("%LOCALAPPDATA%\\Microsoft\\WindowsApps")) == "windowsapps"
    assert path._which_folder("C:\\Users\\x\\AppData\\Local\\Programs\\Python\\Python312\\Scripts") == "python-scripts"


def test_looks_at_this_computer():
    data = path.look()
    json.dumps(data)
    assert set(data) == set(sample.look())
    assert all(set(p) == set(sample.look()["parts"][0]) for p in data["parts"])
    for lang in texts.LANGUAGES:
        told = path.tell(data, lang)
        assert told["headline"] and len(told["folders"]) == len(data["parts"])


def test_shadowing_is_found(tmp_path, monkeypatch):
    first, second = tmp_path / "first", tmp_path / "second"
    for folder in (first, second):
        folder.mkdir()
        program = folder / ("tool.exe" if _path.WINDOWS else "tool")
        program.write_text("")
        program.chmod(0o755)
    parts = [{"from": "user", "raw": str(f), "folder": str(f)} for f in (first, second)]
    monkeypatch.setattr(_path, "parts", lambda: parts)
    data = path._look()
    assert data["parts"][0]["hides"] == [{"folder": 1, "commands": ["tool"], "count": 1}]


def test_the_sample_tells_both_languages():
    for lang in texts.LANGUAGES:
        told = path.tell(sample.look(), lang)
        assert told["problems"] and told["how"]


def test_both_languages_have_the_same_keys():
    en = {k for k in texts.texts("en") if k.startswith("path.")}
    es = {k for k in texts.texts("es") if k.startswith("path.")}
    assert en == es
