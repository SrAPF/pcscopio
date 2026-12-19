"""Tests of "Outdated"."""
import datetime
import json
import re

import pytest

from pcscopio import outdated, texts
from tools.sample import outdated as sample

TODAY = datetime.date(2026, 12, 19)


def found(name, version=""):
    """The rules that say it has stopped getting fixes."""
    findings = outdated.match([{"name": name, "version": version}])
    return [f["id"] for f in findings if outdated.last_day(f["end"]) < TODAY]


@pytest.mark.parametrize("name, version, rule", [
    ("Microsoft Office Professional Plus 2016", "16.0.4266.1001", "office2016"),
    ("Microsoft Office Hogar y Estudiantes 2019 - es-es", "16.0.10827.20181", "office2019"),
    ("Microsoft Visio Professional 2013", "15.0.4569.1506", "office2013"),
    ("Adobe Flash Player 32 NPAPI", "32.0.0.465", "flash"),
    ("Adobe Reader XI (11.0.23)", "11.0.23", "reader11"),
    ("Adobe Acrobat Reader 2017", "17.011.30204", "acrobat2017"),
    ("Microsoft Silverlight", "5.1.50918.0", "silverlight"),
    ("Skype versión 8.98", "8.98", "skype"),
    ("Java 7 Update 80", "7.0.800", "java"),
    ("Python 2.7.18", "2.7.18150", "python"),
    ("Node.js", "16.20.2", "node"),
    ("Oracle VM VirtualBox 6.1.50", "6.1.50", "virtualbox6"),
])
def test_finds_what_no_longer_gets_fixes(name, version, rule):
    assert found(name, version) == [rule]


@pytest.mark.parametrize("name, version", [
    ("Microsoft 365 Apps for enterprise - en-us", "16.0.18129.20158"),
    ("Microsoft Office 365 ProPlus 2016", "16.0.1"),  # an old name of Microsoft 365, which is supported
    ("Microsoft Access database engine 2016 (English)", "16.0.5044.1000"),
    ("Microsoft Office Proofing Tools 2016 - Español", "16.0.4266.1001"),
    ("Adobe Acrobat Reader DC", "24.004.20220"),  # the continuous one: supported
    ("Adobe Acrobat Reader", "25.001.20435"),
    ("Adobe Flash Player 34 PPAPI", "34.0.0.301"),  # the one still made in China, outside this list
    ("Skype for Business 2016", "16.0"), ("Skype Meetings App", "16.2"),
    ("Java 8 Update 401 (64-bit)", "8.0.4010.10"), ("Java(TM) SE Development Kit 21.0.2 (64-bit)", "21.0.2.0"),
    ("Python 3.13.1 (64-bit)", "3.13.1150.0"), ("Python Launcher", "3.13.1150.0"),
    ("Python 3.9.13 Core Interpreter (64-bit)", "3.9.13150.0"),
    ("Node.js", "24.11.1"), ("Oracle VirtualBox 7.2.4", "7.2.4"), ("VLC media player", "2.2.8"),
    ("Adobe Flash Player", ""),  # no version: not sure enough
])
def test_no_false_alarms(name, version):
    assert found(name, version) == []


def test_every_rule_is_well_formed():
    data = outdated.facts()
    for rule in data["programs"]:
        re.compile(rule["match"])
        assert rule.get("runtime") or re.fullmatch(r"\d{4}(-\d\d){0,2}", rule["end"]), rule["id"]
        if rule.get("end"):
            outdated.last_day(rule["end"])
    for info in data["linux"].values():
        for end in info["ends"].values():
            outdated.last_day(end)


def test_windows_versions():
    def system(build, edition="Professional", **more):
        return outdated.windows_system(dict(CurrentBuildNumber=str(build), EditionID=edition, **more))
    ten, _, _ = system(19045, DisplayVersion="22H2")
    assert ten["name"] == "Windows 10 22H2" and ten["end"] == "2025-10-14" and not ten["paid"] and ten["esu"]
    assert system(19045, "Enterprise")[0]["paid"] == "windows"
    assert system(19044, "EnterpriseS") == (None, "Windows 10", "ltsc")
    assert system(20348, "ServerStandard", InstallationType="Server")[2] == "server"
    assert system(22631, "Core")[0]["end"] == "2025-11-11"
    assert system(22631, "Education")[0]["end"] == "2026-11-10"
    assert system(26200)[0] is None and system(26300)[0] is None  # newer than the list: not judged
    assert system(7601, "Ultimate")[0]["end"] == "2020-01-14"


@pytest.mark.parametrize("release, esm, end, note", [
    ({"ID": "ubuntu", "VERSION_ID": "20.04", "PRETTY_NAME": "Ubuntu 20.04.6 LTS"}, False, "2025-05", ""),
    ({"ID": "ubuntu", "VERSION_ID": "10.04"}, False, "2017-04", ""),
    ({"ID": "ubuntu", "VERSION_ID": "24.04"}, False, None, ""),
    ({"ID": "debian", "VERSION_ID": "10"}, False, "2024-06", ""),
    ({"ID": "linuxmint", "VERSION_ID": "6", "NAME": "LMDE"}, False, None, "distro_unknown"),
    ({"ID": "centos", "VERSION_ID": "8", "NAME": "CentOS Stream"}, False, "2024-05", ""),
    ({"ID": "arch"}, False, None, "rolling"),
    ({"ID": "elementary", "VERSION_ID": "7"}, False, None, "distro_unknown"),
    ({}, False, None, "no_release"),
])
def test_linux_releases(release, esm, end, note):
    finding, said = outdated.linux_system(release, esm)
    assert (finding["end"] if finding else None) == end and said == note


def test_ubuntu_pro_is_not_counted():
    finding, _ = outdated.linux_system({"ID": "ubuntu", "VERSION_ID": "18.04"}, esm=True)
    data = {"system": "linux", "os": finding, "os_name": "Ubuntu 18.04", "os_note": "", "findings": [], "count": 0}
    told = outdated.tell(data, "en", TODAY)
    assert told["rows"][0]["level"] == "warning" and "pro status" in told["rows"][0]["detail"]
    assert told["headline"] == texts.t("en", "outdated.headline.check")


def test_reads_os_release(tmp_path):
    (tmp_path / "etc").mkdir()
    (tmp_path / "etc/os-release").write_text('NAME="Ubuntu"\nVERSION_ID="22.04"\nID=ubuntu\n# x\n', encoding="utf-8")
    assert outdated.os_release(str(tmp_path)) == {"NAME": "Ubuntu", "VERSION_ID": "22.04", "ID": "ubuntu"}
    assert outdated.os_release(str(tmp_path / "none")) == {}


def test_dates():
    assert outdated.last_day("2025-10") == datetime.date(2025, 10, 31)
    assert outdated.last_day("2016") == datetime.date(2016, 12, 31)
    assert outdated.when("2025-10-14", "es")[1] == "el 14 de octubre de 2025"
    assert outdated.when("2025-06", "en") == ("month", "June 2025")


@pytest.mark.parametrize("lang", texts.LANGUAGES)
def test_tells_the_sample(lang):
    told = outdated.tell(sample.look(), lang, TODAY)
    assert told["rows"][0]["title"] == "Windows 10 22H2"  # the system first
    assert all(r["level"] == "critical" for r in told["rows"]) and len(told["rows"]) == 5
    assert all(r["tip"] and r["detail"] for r in told["rows"])
    json.dumps(told)


def test_soon_and_far():
    def row(end):
        f = outdated._finding("x", "Some program 1", "1", end, "app")
        return outdated._row(f, "en", TODAY)
    assert row("2027-03")["level"] == "warning" and not row("2027-03")["sure"]
    assert row("2028-01") is None
    assert row("2026-12-18")["sure"] and not row("2026-12-19")["sure"]  # the last day still has fixes


def test_texts_match():
    en, es = (json.loads((texts.DATA / "texts" / lang / "outdated.json").read_text("utf-8")) for lang in ("en", "es"))
    assert en.keys() == es.keys() and all(k.startswith("outdated.") for k in en)
