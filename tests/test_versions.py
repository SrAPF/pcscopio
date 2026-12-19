"""Tests of "Which versions do I have?" and of the PATH helpers it shares with "The PATH explained"."""
import datetime
import json
import os

import pytest

from pcscopio import _path, texts, versions
from tools.sample import versions as sample

DAY = datetime.date(2026, 12, 18)


def tool(tid, copies, commands, extra=None):
    return {"id": tid, "copies": copies, "commands": commands, "extra": extra or {}}


def copy(path, version, where="path", label="", default=False):
    return {"path": path, "version": version, "where": where, "label": label, "default": default}


def told(*tools, lang="en"):
    return versions.tell({"system": "windows", "tools": list(tools)}, lang, DAY)


def keys(result):
    return [f["title"] for f in result["findings"]]


@pytest.mark.parametrize("tid, version, expected", [
    ("python", "3.10.11", "3.10"), ("node", "v20.11.0", "20"), ("java", "1.8.0_391", "8"), ("java", "17.0.2", "17"),
    ("dotnet", "8.0.34", "8"), ("dotnet", "3.1.32", "3.1"), ("php", "8.2.12", "8.2"), ("python", "", ""),
])
def test_series(tid, version, expected):
    assert versions.series(tid, version) == expected


def test_support():
    assert versions.support("python", "3.8.10", DAY) == ("ended", "2024-10")
    assert versions.support("php", "8.2.1", DAY) == ("ending", "2026-12")
    assert versions.support("python", "3.13.1", DAY) is None
    assert versions.support("git", "2.40.0", DAY) is None  # nothing known is not an end


def test_python_store_shortcut_and_oldest():
    a, b, stub = copy("C:\\P\\Python38\\python.exe", "3.8.10", "registry"), \
        copy("C:\\P\\Python313\\python.exe", "3.13.1", "registry"), copy("C:\\W\\python3.exe", "", "stub")
    result = told(tool("python", [a, b, stub], [{"name": "python", "path": a["path"], "copy": 0},
                                                {"name": "python3", "path": stub["path"], "copy": 2}]))
    found = " | ".join(keys(result))
    assert "python3 opens the Microsoft Store" in found
    assert "python opens the oldest, 3.8.10" in found
    assert "Python 3.8.10 no longer gets fixes" in found
    assert result["tools"][0]["value"] == "3.8.10"


def test_python_opening_the_store_is_the_worst():
    stub = copy("C:\\W\\python.exe", "", "stub")
    real = copy("C:\\P\\python.exe", "3.12.1", "registry")
    result = told(tool("python", [stub, real], [{"name": "python", "path": stub["path"], "copy": 0}]))
    assert result["findings"][0]["level"] == "critical" and result["headline"] == result["findings"][0]["title"]
    alone = told(tool("python", [stub], [{"name": "python", "path": stub["path"], "copy": 0}]))
    assert alone["findings"][0]["level"] == "info"


def test_pip_for_another_python(tmp_path):
    a, b = tmp_path / "a" / "python.exe", tmp_path / "b" / "python.exe"
    result = told(tool("python", [copy(str(a), "3.11.2"), copy(str(b), "3.12.1")],
                       [{"name": "python", "path": str(a), "copy": 0}, {"name": "pip", "path": "x", "copy": -1}],
                       {"pip": {"path": "x", "python": str(b)}}))
    assert any("pip installs packages for Python 3.12.1" in k for k in keys(result))


def test_a_java_inside_a_program_is_not_yours():
    bundled = copy("C:\\Program Files\\PDF24\\jre\\bin\\java.exe", "1.8.0_200", "folder", label="PDF24")
    result = told(tool("java", [bundled], []))
    assert not result["findings"] and "PDF24" in result["tools"][0]["copies"][0]["notes"][0]


def test_nothing_found():
    result = told(tool("go", [], []), tool("rust", [], []))
    assert result["headline"] and not result["tools"] and "Go, Rust" in result["notes"][0]


def test_the_sample_tells_both_languages():
    for lang in texts.LANGUAGES:
        result = versions.tell(sample.look(), lang)
        assert result["headline"] and result["tools"]


def test_reads_this_computer():
    data = versions.look()
    json.dumps(data)
    assert {t["id"] for t in data["tools"]} <= set(versions.TOOLS)
    sample_keys = {k for t in sample.look()["tools"] for c in t["copies"] for k in c}
    assert all(set(c) == sample_keys for t in data["tools"] for c in t["copies"])
    for lang in texts.LANGUAGES:
        assert versions.tell(data, lang)["headline"]


def test_both_languages_have_the_same_keys():
    en = {k for k in texts.texts("en") if k.startswith("versions.")}
    es = {k for k in texts.texts("es") if k.startswith("versions.")}
    assert en == es


def test_end_dates_are_well_written():
    for tid, ends in versions._ends().items():
        for series, end in ends.items():
            assert datetime.datetime.strptime(end, "%Y-%m"), (tid, series)


# ---------- the shared PATH helpers ----------

def test_version_in():
    assert _path.version_in("git version 2.43.0.windows.1") == "2.43.0"
    assert _path.version_in("v20.11.0") == "20.11.0"
    assert _path.version_in("Python 3.12.1") == "3.12.1"
    assert _path.version_in("nothing") == ""


def test_finds_the_first_copy_in_order(tmp_path):
    first, second = tmp_path / "first", tmp_path / "second"
    for folder in (first, second):
        folder.mkdir()
        tool_file = folder / ("tool.exe" if _path.WINDOWS else "tool")
        tool_file.write_text("")
        tool_file.chmod(0o755)
    folders = [str(first), str(first), str(tmp_path / "missing"), str(second)]
    found = _path.find("tool", folders)
    assert [os.path.dirname(f) for f in found] == [str(first), str(second)]
    assert _path.which("tool", folders) == found[0]


def test_expands_like_windows():
    expand = _path.expander({"Base": "C:\\Tools"}, {"Mine": "%BASE%\\mine"})
    assert expand("%mine%\\bin") == "C:\\Tools\\mine\\bin"
    assert expand("%NOT_DEFINED_HERE%\\x") == "%NOT_DEFINED_HERE%\\x"
