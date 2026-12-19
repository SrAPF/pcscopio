"""Tests of "Variables"."""
import json
import os

import pytest

from pcscopio import texts, variables
from tools.sample import variables as sample

TEXTS = texts.DATA / "texts"
WORD = "s3cr3t-Value-42"  # never to be seen anywhere


@pytest.mark.parametrize("name, hidden", [
    ("GITHUB_TOKEN", True), ("AWS_SECRET_ACCESS_KEY", True), ("DB_PASSWORD", True), ("OPENAI_API_KEY", True),
    ("NPM_AUTH", True), ("MY_CREDENTIALS", True), ("DB_PASS", True), ("SENTRY_DSN", True), ("PWD", False),
    ("OLDPWD", False), ("JAVA_HOME", False), ("PATHEXT", False), ("LANG", False), ("COMPASS", False),
])
def test_names_that_look_secret(name, hidden):
    assert variables.secret(name) is hidden


def test_proxy_shows_only_the_computer_and_port():
    assert variables.proxy_address("http://alex:hunter2@proxy.example.com:8080/") == "proxy.example.com:8080"
    assert variables.proxy_address("proxy.example.com:3128") == "proxy.example.com:3128"
    assert variables.mask("postgres://alex:hunter2@db.example.com/app") == "postgres://***@db.example.com/app"


def test_explanations_are_complete():
    known = json.loads((texts.DATA / "variables.json").read_text("utf-8"))
    ids = [e["id"] for e in known]
    assert len(ids) == len(set(ids))
    for e in known:
        assert e["kind"] in ("folder", "file", "folders", "text", "proxy", "tls", "ca", "preload"), e["id"]
        assert e["what"]["en"] and e["what"]["es"] and all(n == n.upper() for n in e["names"]), e["id"]
    assert not [n for e in known for n in e["names"] if variables.secret(n)]
    assert variables.which("CUDA_PATH_V12_4")["id"] == "cuda" and variables.which("lc_time")["id"] == "language"


def _clean(monkeypatch, values):
    for name in list(os.environ):
        monkeypatch.delenv(name)
    for name, value in values.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(variables, "_cache", {"at": -variables.CACHE, "data": None})


def test_findings_and_secrets_never_shown(monkeypatch, tmp_path):
    _clean(monkeypatch, {"MY_API_TOKEN": WORD, "JAVA_HOME": str(tmp_path / "gone-jdk"), "PYTHONHOME": str(tmp_path),
                         "HTTPS_PROXY": f"http://alex:{WORD}@proxy.example.com:3128",
                         "NODE_TLS_REJECT_UNAUTHORIZED": "0", "LD_PRELOAD": "/opt/spy.so", "LONG_ONE": "x" * 3000})
    if variables.WINDOWS:
        monkeypatch.setattr(variables, "_registry", lambda root, path: {})
    else:
        monkeypatch.setattr(variables, "LINUX_FILES", ())
    data = variables.look()
    told = variables.tell(data, "en")
    everything = json.dumps(data) + json.dumps(told) + json.dumps(variables.tell(data, "es"))
    assert WORD not in everything
    found = {(p["name"], p["level"]) for p in told["problems"]}
    assert {("JAVA_HOME", "warning"), ("PYTHONHOME", "critical"), ("HTTPS_PROXY", "warning"),
            ("NODE_TLS_REJECT_UNAUTHORIZED", "critical"), ("LD_PRELOAD", "warning"), ("LONG_ONE", "info"),
            ("MY_API_TOKEN", "info")} <= found
    proxy = next(p for p in told["problems"] if p["name"] == "HTTPS_PROXY")
    assert "proxy.example.com:3128" in proxy["title"]
    row = next(r for r in told["variables"] if r["name"] == "MY_API_TOKEN")
    assert row["value"] == "set (hidden)" and row["secret"]


def test_linux_files_are_read_without_running_them(monkeypatch, tmp_path):
    rc = tmp_path / ".bashrc"
    rc.write_text('export GOPATH="$HOME/go"\nexport STRIPE_SECRET=' + WORD + '\nFOO=not-exported\n'
                  "export EDITOR=vim  # mine\nexport NOW=$(date)\n", "utf-8")
    env = tmp_path / "environment"
    env.write_text('JAVA_HOME="/usr/lib/jvm/gone"\n', "utf-8")
    _clean(monkeypatch, {"EDITOR": "nano"})
    monkeypatch.setattr(variables, "LINUX_FILES", (str(env), str(rc)))
    data = variables._look_linux()
    found = {v["name"]: v for v in data["variables"]}
    assert "FOO" not in found and found["GOPATH"]["files"][0]["raw"] == "$HOME/go"
    assert found["NOW"]["files"][0]["raw"] == "$(date)" and found["STRIPE_SECRET"]["files"][0]["raw"] is None
    assert found["EDITOR"]["changed"] and found["EDITOR"]["value"] == "nano"
    assert found["JAVA_HOME"]["value"] == "/usr/lib/jvm/gone" and not found["JAVA_HOME"]["process"]
    told = variables.tell(data, "en")
    assert WORD not in json.dumps(data) + json.dumps(told)
    assert ("STRIPE_SECRET", "warning") in {(p["name"], p["level"]) for p in told["problems"]}


@pytest.mark.skipif(not variables.WINDOWS, reason="the registry is Windows'")
def test_windows_account_and_computer(monkeypatch):
    keys = {"Environment": {"JAVA_HOME": ("C:\\nowhere\\jdk", False), "GH_TOKEN": (None, False),
                            "TOOLS": ("%NOT_DEFINED_ANYWHERE%\\bin", True)},
            variables._path.SESSION: {"JAVA_HOME": ("C:\\Program Files\\Java\\jdk-21", False)}}
    monkeypatch.setattr(variables, "_registry", lambda root, path: keys.get(path, {}))
    _clean(monkeypatch, {"JAVA_HOME": "C:\\old\\jdk"})
    told = variables.tell(variables.look(), "en")
    found = {(p["name"], p["level"]) for p in told["problems"]}
    assert {("JAVA_HOME", "info"), ("GH_TOKEN", "warning"), ("TOOLS", "warning")} <= found
    row = next(r for r in told["variables"] if r["name"] == "JAVA_HOME")
    assert row["value"] == "C:\\nowhere\\jdk" and row["notes"]  # the account's value wins; changed since started


@pytest.mark.parametrize("lang", ["en", "es"])
def test_sample_in_words(lang):
    told = variables.tell(sample.look(), lang)
    assert len(told["variables"]) == 20
    assert {p["name"] for p in told["problems"] if p["level"] == "critical"} == {
        "PYTHONHOME", "NODE_TLS_REJECT_UNAUTHORIZED"}
    json.dumps(told)


def test_texts_match():
    en = json.loads((TEXTS / "en" / "variables.json").read_text("utf-8"))
    es = json.loads((TEXTS / "es" / "variables.json").read_text("utf-8"))
    assert en.keys() == es.keys() and all(k.startswith("variables.") for k in en)
    assert not any("\u2014" in v for v in [*en.values(), *es.values()])


def test_console(capsys):
    variables.show(variables.tell(sample.look(), "en"), "en", True)
    out = capsys.readouterr().out
    assert "JAVA_HOME" in out and "set (hidden)" in out
