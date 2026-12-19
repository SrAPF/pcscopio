"""Tests of "Accounts"."""
import time

import pytest

from pcscopio import accounts, texts
from pcscopio.monitor import WINDOWS
from tools.sample import accounts as sample


def card(lang="en", **known):
    values = {"name": "someone", "admin": False, "enabled": True, "login": True, "used_here": True,
              "last": time.time() - 86400, "microsoft": False, "password_days": 10}
    values.update(known)
    return accounts._card(accounts._account(**values), "windows", lang)


@pytest.mark.parametrize("known, level", [
    ({}, "ok"),
    ({"admin": True}, "ok"),
    ({"admin": True, "me": True, "last": None, "used_here": False}, "ok"),
    ({"admin": True, "used_here": False, "last": None}, "warning"),
    ({"admin": True, "last": time.time() - 200 * 86400}, "warning"),
    ({"admin": False, "last": time.time() - 200 * 86400}, "ok"),
    ({"admin": True, "enabled": False, "login": False, "used_here": False, "last": None}, "ok"),
    ({"builtin": "guest"}, "warning"),
    ({"builtin": "administrator", "admin": True}, "warning"),
    ({"locked": True}, "warning"),
])
def test_judges_accounts(known, level):
    for lang in ("en", "es"):
        assert card(lang, **known)["level"] == level


def test_the_forgotten_administrator_is_the_headline_and_switched_off_ones_are_only_named():
    told = accounts.tell(sample.look(), "en")
    assert told["headline"].startswith("support") and told["level"] == "warning"
    assert [c["name"] for c in told["cards"]] == ["support", "alex", "kids"]
    assert any("Guest" in n for n in told["notes"])


def test_never_shows_the_password_age_of_microsoft_accounts():
    labels = [label for label, _ in card(microsoft=True)["facts"]]
    assert texts.t("en", "accounts.fact.password") not in labels


def test_reads_linux_accounts(tmp_path, monkeypatch):
    files = {"/etc/passwd": "root:x:0:0:root:/root:/bin/bash\ndaemon:x:1:1::/:/usr/sbin/nologin\n"
                            "ana:x:1000:1000:Ana,,,:/home/ana:/bin/bash\nold:x:1001:1001::/home/old:/usr/sbin/nologin\n",
             "/etc/group": "sudo:x:27:ana\nwheel:x:10:\n", "/etc/login.defs": "UID_MIN 1000\nUID_MAX 60000\n"}
    monkeypatch.setattr(accounts.sec, "read", files.get)
    monkeypatch.setattr(accounts, "_last_logins", lambda: {"ana": time.time() - 3600})
    import types
    pwd = types.SimpleNamespace(getpwuid=lambda _: types.SimpleNamespace(pw_name="ana"))
    monkeypatch.setitem(__import__("sys").modules, "pwd", pwd)
    monkeypatch.setattr(accounts.os, "getuid", lambda: 1000, raising=False)
    data = accounts._linux()
    assert data["system_count"] == 2 and [a["name"] for a in data["accounts"]] == ["ana", "old"]
    ana, old = data["accounts"]
    assert ana["admin"] and ana["me"] and ana["full_name"] == "Ana" and not old["login"]
    told = accounts.tell(data, "es")
    assert told["headline"] == texts.t("es", "accounts.headline_one")


def test_both_languages_have_the_same_keys():
    en = {k for k in texts.texts("en") if k.startswith("accounts.")}
    es = {k for k in texts.texts("es") if k.startswith("accounts.")}
    assert en == es


@pytest.mark.skipif(not WINDOWS, reason="the sample is a Windows computer")
def test_the_sample_has_the_same_shape():
    real, data = accounts.look(), sample.look()
    assert set(real) == set(data)
    assert all(set(a) == set(data["accounts"][0]) for a in real["accounts"] + data["accounts"])
