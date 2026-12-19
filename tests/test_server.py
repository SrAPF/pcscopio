"""Tests of "Server review". Its module is server_review: pcscopio/server.py is the page's own server."""
import pytest

from pcscopio import server_review as review
from pcscopio import texts
from tools.sample import server as sample


def write(root, path, text):
    file = root / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text)


def test_sshd_first_value_wins_and_includes_are_read_in_place(tmp_path):
    write(tmp_path, "etc/ssh/sshd_config.d/50-cloud.conf", "PasswordAuthentication no\n")
    write(tmp_path, "etc/ssh/sshd_config", "Include /etc/ssh/sshd_config.d/*.conf\nPort 2222\n"
                    "PasswordAuthentication yes\nPermitRootLogin yes\nMatch User alex\n  PermitRootLogin no\n")
    ssh = review.read_sshd(tmp_path)
    assert ssh["installed"] and ssh["read"]
    assert review.ssh_settings(ssh) == (False, True, 2222)


def test_sshd_defaults_and_absence(tmp_path):
    assert not review.read_sshd(tmp_path)["installed"]
    write(tmp_path, "etc/ssh/sshd_config", "# nothing changed\n")
    assert review.ssh_settings(review.read_sshd(tmp_path)) == (True, False, 22)
    write(tmp_path, "etc/ssh/sshd_config", "PasswordAuthentication no\nKbdInteractiveAuthentication yes\nUsePAM yes\n")
    assert review.ssh_settings(review.read_sshd(tmp_path))[0]  # PAM can still ask for the password


def test_reads_apt_simulation():
    text = ("NOTE: This is only a simulation!\n"
            "Inst openssl [3.0.2-0ubuntu1.15] (3.0.2-0ubuntu1.18 Ubuntu:22.04/jammy-security [amd64])\n"
            "Inst vim [2:8.2] (2:8.2.1 Ubuntu:22.04/jammy-updates [amd64])\n"
            "Inst linux-image-6.8.0-52 (6.8.0-52.53 Ubuntu:24.04/noble-security [amd64])\n"
            "Conf openssl (3.0.2-0ubuntu1.18 Ubuntu:22.04/jammy-security [amd64])\n")
    assert review.read_apt(text) == (2, 1)


@pytest.mark.parametrize("total, security, days, level", [
    (0, 0, 1, "ok"), (3, 0, 1, "warning"), (3, 2, 1, "critical"), (0, 0, 30, "unknown")])
def test_judges_updates(total, security, days, level):
    check = review._updates_check("apt", total, security, days)
    assert check["level"] == level
    told = review._tell_check(check, "es")
    assert told["title"] and (told["fix"] or level == "ok")


def test_reboot_note(tmp_path):
    write(tmp_path, "run/reboot-required", "")
    write(tmp_path, "run/reboot-required.pkgs", "linux-image-generic\nlinux-image-generic\n")
    check = review._reboot(tmp_path)
    assert check["level"] == "warning" and check["values"]["packages"] == ["linux-image-generic"]


def test_every_check_has_words_in_both_languages():
    told = {lang: review.tell(sample.look(), lang) for lang in ("en", "es")}
    assert len(told["en"]["checks"]) == len(sample.look()["checks"])
    assert told["en"]["headline"].startswith("4 things")
    for c in told["es"]["checks"]:
        assert "{" not in c["title"] + c["detail"] + c["fix"]


def test_windows_explains_what_to_do_instead():
    told = review.tell({"system": "windows", "checks": []}, "en")
    assert told["list"] and "python3 -m pcscopio server" in told["notes"][0]


def test_both_languages_have_the_same_keys():
    en = {k for k in texts.texts("en") if k.startswith("server.")}
    es = {k for k in texts.texts("es") if k.startswith("server.")}
    assert en == es


def test_the_sample_has_the_same_shape():
    real = review.look()
    data = sample.look()
    assert set(real) <= set(data) | {"admin"}
    if real["system"] == "linux":
        assert {c["id"] for c in real["checks"]} <= {c["id"] for c in data["checks"]} | {"ssh"}
