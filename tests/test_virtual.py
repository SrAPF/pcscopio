"""Tests of "Virtual machines"."""
import json
import os

import pytest

from pcscopio import texts, virtual
from tools.sample import virtual as sample

TEXTS = texts.DATA / "texts"
VBOX = """<?xml version="1.0"?>
<VirtualBox xmlns="http://www.virtualbox.org/" version="1.12-windows"><Global>
<MachineRegistry>
  <MachineEntry uuid="{1}" src="{machines}/Test/Test.vbox"/>
  <MachineEntry uuid="{2}" src="{machines}/Gone/Gone.vbox"/>
</MachineRegistry>
<SystemProperties defaultMachineFolder="{machines}"/>
</Global></VirtualBox>"""
MACHINE = """<?xml version="1.0"?>
<VirtualBox xmlns="http://www.virtualbox.org/"><Machine uuid="{1}" name="Test machine">
<MediaRegistry><HardDisks>
  <HardDisk uuid="{a}" location="Test.vdi" format="VDI">
    <HardDisk uuid="{b}" location="Snapshots/{b}.vdi" format="VDI"/>
  </HardDisk>
  <HardDisk uuid="{c}" location="Missing.vdi" format="VDI"/>
</HardDisks></MediaRegistry></Machine></VirtualBox>"""


def write(path, data=b""):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes) else data.encode())


@pytest.fixture
def home(tmp_path, monkeypatch):
    """A made-up user folder, and nothing of this computer."""
    monkeypatch.setattr(os.path, "expanduser", lambda p: p.replace("~", str(tmp_path), 1))
    for name in ("VBOX_USER_HOME", "APPDATA", "LOCALAPPDATA"):
        monkeypatch.setenv(name, str(tmp_path / name))
    monkeypatch.setattr(virtual, "HYPERV_DISKS", ())
    monkeypatch.setattr(virtual, "_wsl", lambda machines: None)
    monkeypatch.setattr(virtual, "_cache", {"at": -virtual.CACHE, "data": None})
    return tmp_path


def test_virtualbox_machines_disks_and_leftovers(home):
    machines = home / "VMs"
    write(home / "VBOX_USER_HOME" / "VirtualBox.xml", VBOX.replace("{machines}", machines.as_posix()))
    write(machines / "Test" / "Test.vbox", MACHINE)
    write(machines / "Test" / "Test.vdi", bytes(8192))
    write(machines / "Test" / "Snapshots" / "{b}.vdi", bytes(4096))
    write(machines / "Test" / "Snapshots" / "state.sav", bytes(4096))
    write(machines / "Old" / "Old.vdi", bytes(4096))             # in no machine: left over
    data = virtual.look()
    found = {m["name"]: m for m in data["machines"]}
    assert set(found) == {"Test machine", "Gone"}
    test = found["Test machine"]
    assert [(os.path.basename(d["path"]), d["snapshot"], d["exists"]) for d in test["disks"]] == [
        ("Test.vdi", False, True), ("{b}.vdi", True, True), ("Missing.vdi", False, False)]
    assert test["others"] >= 4096 and test["total"] >= 8192 + 4096 + 4096
    assert found["Gone"]["exists"] is False
    assert [os.path.basename(d["path"]) for d in data["loose"]] == ["Old.vdi"]
    told = virtual.tell(data, "en")
    titles = " ".join(p["title"] for p in told["problems"])
    assert "Gone" in titles and "Test machine" in titles and "A disk file" in titles


def test_open_folder_only_where_something_was_found(home, monkeypatch):
    opened = []
    monkeypatch.setattr(virtual.disk, "open_folder", lambda f: opened.append(f) or True)
    write(home / "VMs" / "Old.vdi", bytes(10))
    monkeypatch.setattr(virtual, "_virtualbox", lambda machines: str(home / "VMs"))
    virtual.look()
    assert virtual.open_folder(str(home / "VMs")) and not virtual.open_folder(str(home))
    assert opened == [str(home / "VMs")]


def test_vmware_machine_and_its_pieces(home, monkeypatch):
    folder = home / "Machines" / "Kali"
    vmx = folder / "Kali.vmx"
    listing = f'vmlist1.config = "{vmx}"\nvmlist1.DisplayName = "Kali"\n'
    write(home / "APPDATA" / "VMware" / "inventory.vmls", listing)
    write(home / ".vmware" / "inventory.vmls", listing)
    write(vmx, 'displayName = "Kali Linux"\nscsi0:0.fileName = "Kali-000001.vmdk"\n'
               'ide1:0.deviceType = "cdrom-image"\nide1:0.fileName = "kali.iso"\n')
    for name in ("Kali.vmdk", "Kali-s001.vmdk", "Kali-000001.vmdk", "Other.vmdk"):
        write(folder / name, bytes(4096))
    found = []
    virtual._vmware(found)
    assert [m["name"] for m in found] == ["Kali Linux"]
    names = sorted((os.path.basename(d["path"]), d["snapshot"]) for d in found[0]["disks"])
    assert names == [("Kali-000001.vmdk", True), ("Kali-s001.vmdk", False), ("Kali.vmdk", False)]


def test_libvirt_machines(home):
    image = home / ".local" / "share" / "libvirt" / "images" / "debian.qcow2"
    write(image, bytes(4096))
    write(home / ".config" / "libvirt" / "qemu" / "debian.xml",
          f"<domain type='kvm'><name>debian12</name><devices><disk type='file' device='disk'>"
          f"<source file='{image}'/></disk><disk type='file' device='cdrom'><source file='/x.iso'/></disk>"
          f"</devices></domain>")
    found = []
    virtual._libvirt(found)
    assert [(m["name"], m["kind"], len(m["disks"])) for m in found] == [("debian12", "libvirt", 1)]


@pytest.mark.skipif(os.name != "nt", reason="the registry is Windows'")
def test_wsl_from_the_registry(tmp_path, monkeypatch):
    base = tmp_path / "Ubuntu"
    write(base / "ext4.vhdx", bytes(4096))
    keys = {virtual.LXSS: {"DefaultDistribution": "{x}"},
            virtual.LXSS + "\\{x}": {"DistributionName": "Ubuntu", "BasePath": "\\\\?\\" + str(base), "Version": 2},
            virtual.LXSS + "\\{y}": {"DistributionName": "Old", "BasePath": str(tmp_path / "gone"), "Version": 2}}
    monkeypatch.setattr(virtual._path, "registry_keys", lambda root, path: ["{x}", "{y}"])
    monkeypatch.setattr(virtual._path, "registry_values", lambda root, path: keys.get(path, {}))
    found = []
    virtual._wsl(found)
    assert [(m["name"], m["default"], m["base_exists"], m["disks"][0]["exists"]) for m in found] == [
        ("Ubuntu", True, True, True), ("Old", False, False, False)]


@pytest.mark.parametrize("lang", ["en", "es"])
def test_sample_in_words(lang):
    told = virtual.tell(sample.look(), lang)
    assert len(told["machines"]) == 5 and len(told["loose"]) == 2
    levels = [p["level"] for p in told["problems"]]
    assert levels.count("warning") == 3 and "info" in levels
    json.dumps(told)


def test_texts_match():
    en = json.loads((TEXTS / "en" / "virtual.json").read_text("utf-8"))
    es = json.loads((TEXTS / "es" / "virtual.json").read_text("utf-8"))
    assert en.keys() == es.keys() and all(k.startswith("virtual.") for k in en)
    for kind in virtual.KINDS:
        assert f"virtual.kind.{kind}" in en and f"virtual.how.{kind}" in en
    assert not any("\u2014" in v for v in [*en.values(), *es.values()])


def test_console(capsys):
    virtual.show(virtual.tell(sample.look(), "en"), "en", True)
    assert "Windows 11 test" in capsys.readouterr().out
