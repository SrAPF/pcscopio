"""Virtual machines: which there are and how much disk they take. It only reads the files and the registry where
VirtualBox, VMware, Hyper-V, WSL, Docker and libvirt keep them. It never starts, stops or changes a machine, and
never runs their tools (wsl.exe could start one)."""
import ctypes
import glob
import os
import re
import stat
import threading
import time
import xml.etree.ElementTree as ElementTree

from . import _path, disk
from .console import bold, paragraph
from .monitor import WINDOWS
from .texts import number, size, t

if WINDOWS:
    import winreg
    _kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel.GetCompressedFileSizeW.argtypes = [ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_ulong)]
    _kernel.GetCompressedFileSizeW.restype = ctypes.c_ulong

CACHE = 120
DISKS = (".vdi", ".vmdk", ".vhd", ".vhdx", ".avhdx", ".qcow2")
LXSS = "Software\\Microsoft\\Windows\\CurrentVersion\\Lxss"
FOLDER_FILES = 20000   # files added up in one machine's folder at most
BIG = 20 * 2**30       # a disk this big is worth looking at
HYPERV_DISKS = ("C:\\ProgramData\\Microsoft\\Windows\\Virtual Hard Disks",
                "C:\\Users\\Public\\Documents\\Hyper-V\\Virtual hard disks")

_cache = {"at": -CACHE, "data": None}
_found = set()  # folders of the last look: the only ones the page may ask to open
_lock = threading.Lock()


def look():
    with _lock:
        if time.monotonic() - _cache["at"] >= CACHE:
            _cache["data"] = _look()
            _cache["at"] = time.monotonic()
            _found.clear()
            data = _cache["data"]
            _found.update(_key(m["folder"]) for m in data["machines"] if m["folder"])
            _found.update(_key(os.path.dirname(d["path"])) for d in data["loose"])
        return _cache["data"]


def _look():
    machines, folders = [], []
    box = _virtualbox(machines)
    folders.append(box)
    folders += _vmware(machines)
    if WINDOWS:
        _wsl(machines)
        local = os.environ.get("LOCALAPPDATA", "")
        if local:
            folders += [os.path.join(local, "wsl"), os.path.join(local, "Docker", "wsl")]
            folders += glob.glob(os.path.join(glob.escape(local), "Packages", "*", "LocalState"))
        folders += HYPERV_DISKS
    else:
        _libvirt(machines)
        share = os.path.expanduser("~/.local/share")
        folders += [os.path.join(share, "libvirt", "images"), os.path.join(share, "gnome-boxes", "images"),
                    "/var/lib/libvirt/images"]
    linked = {_key(d["path"]) for m in machines for d in m["disks"]}
    loose = _loose([f for f in folders if f], linked)
    if WINDOWS:
        # Docker Desktop keeps its disks in its own folder, outside the list of WSL distributions.
        docker = [d for d in loose if "\\docker\\wsl\\" in _key(d["path"])]
        if docker:
            disks = [dict(d, snapshot=False) for d in docker]
            own = next((m for m in machines if m["kind"] == "docker"), None)
            if own:
                own["disks"] += disks
            else:
                machines.append(_machine("docker", "Docker Desktop", "", os.path.dirname(docker[0]["path"]), disks))
            loose = [d for d in loose if d not in docker]
    for m in machines:
        _add_up(m)
    hyperv = WINDOWS and bool(_path.registry_keys(winreg.HKEY_LOCAL_MACHINE,
                                                  "SYSTEM\\CurrentControlSet\\Services\\vmms"))
    private = "" if WINDOWS or os.access("/var/lib/libvirt/images", os.R_OK) or \
        not os.path.isdir("/var/lib/libvirt/images") else "/var/lib/libvirt/images"
    return {"system": "windows" if WINDOWS else "linux", "machines": machines, "loose": loose, "hyperv": hyperv,
            "private": private, "places": sorted({f for f in folders if f and os.path.isdir(f)})}


def _key(path):
    return os.path.normcase(os.path.normpath(path)) if path else ""


def _machine(kind, name, config, folder, disks, **more):
    return {"kind": kind, "name": name, "config": config, "folder": folder,
            "exists": _path.exists(config) if config else True, "disks": disks, "total": 0, "others": 0, **more}


def _disk(path, snapshot=False):
    found = _size(path)
    # None: it can't be told, such as on a disk that isn't plugged in.
    return {"path": path, "size": found or 0, "exists": True if found is not None else _path.exists(path),
            "snapshot": snapshot}


def _size(path):
    """The space a file really takes, or None if it isn't there. A sparse file takes less than it says."""
    try:
        info = os.stat(path)
    except (OSError, ValueError):
        return None
    if not stat.S_ISREG(info.st_mode):
        return None
    if not WINDOWS:
        return info.st_blocks * 512
    high = ctypes.c_ulong(0)
    ctypes.set_last_error(0)
    low = _kernel.GetCompressedFileSizeW(path, ctypes.byref(high))
    if low == 0xFFFFFFFF and ctypes.get_last_error():
        return info.st_size
    return (high.value << 32) + low


def _add_up(m):
    """A machine's total: its disks, plus what else is in its folder (saved memory, snapshots, logs)."""
    m["total"] = sum(d["size"] for d in m["disks"])
    if not m["folder"] or m["kind"] in ("wsl", "docker", "libvirt") or not os.path.isdir(m["folder"]):
        return
    counted, seen = {_key(d["path"]) for d in m["disks"]}, 0
    for top, _, names in os.walk(m["folder"]):
        for name in names:
            seen += 1
            if seen > FOLDER_FILES:
                return
            path = os.path.join(top, name)
            if _key(path) not in counted:
                m["others"] += _size(path) or 0
    m["total"] += m["others"]


def _xml(path):
    try:
        return ElementTree.fromstring(_path.read_text(path, 4 * 2**20))
    except ElementTree.ParseError:
        return None


def _tag(element):
    return element.tag.rsplit("}", 1)[-1]


# ---------- VirtualBox ----------

def _virtualbox(machines):
    """Its machines, from its list in VirtualBox.xml. Returns its usual folder for machines."""
    home = os.path.expanduser("~")
    places = [os.environ.get("VBOX_USER_HOME", "")]
    places += [os.path.join(home, ".VirtualBox")] if WINDOWS else [os.path.join(home, ".config", "VirtualBox"),
                                                                    os.path.join(home, ".VirtualBox")]
    usual = os.path.join(home, "VirtualBox VMs")
    found = next((p for p in places if p and os.path.isfile(os.path.join(p, "VirtualBox.xml"))), "")
    root = _xml(os.path.join(found, "VirtualBox.xml")) if found else None
    if root is None:
        return usual
    known = {}
    for e in root.iter():
        if _tag(e) == "HardDisk" and e.get("uuid") and e.get("location"):
            known[e.get("uuid")] = os.path.join(found, e.get("location"))
        elif _tag(e) == "SystemProperties" and e.get("defaultMachineFolder"):
            usual = e.get("defaultMachineFolder")
    for e in root.iter():
        if _tag(e) == "MachineEntry" and e.get("src"):
            src = os.path.join(found, e.get("src"))
            name = os.path.splitext(os.path.basename(src))[0]
            machine = _machine("virtualbox", name, src, os.path.dirname(src), [])
            vbox = _xml(src) if machine["exists"] else None
            if vbox is not None:
                machine["name"] = next((x.get("name") for x in vbox.iter() if _tag(x) == "Machine"), name) or name
                machine["disks"] = _vbox_disks(vbox, os.path.dirname(src), known)
            machines.append(machine)
    return usual


def _vbox_disks(vbox, folder, known):
    disks, inside = [], set()

    def walk(element, snapshot):
        for child in element:
            if _tag(child) == "HardDisk" and child.get("location"):
                inside.add(child.get("uuid"))
                disks.append(_disk(os.path.join(folder, child.get("location")), snapshot))
                walk(child, True)  # a disk inside another holds the changes since a snapshot
            else:
                walk(child, snapshot)
    walk(vbox, False)
    for e in vbox.iter():
        if _tag(e) == "Image" and e.get("uuid") in known and e.get("uuid") not in inside:
            inside.add(e.get("uuid"))
            disks.append(_disk(known[e.get("uuid")]))
    return disks


# ---------- VMware ----------

def _vmware(machines):
    """Its machines, from the lists of machines it opened. Returns its usual folders for machines."""
    home = os.path.expanduser("~")
    if WINDOWS:
        base = os.path.join(os.environ.get("APPDATA", ""), "VMware")
        usual = [os.path.join(home, "Documents", "Virtual Machines")]
    else:
        base, usual = os.path.join(home, ".vmware"), [os.path.join(home, "vmware")]
    found, names = [], {}
    for file in ("inventory.vmls", "preferences.ini", "preferences"):
        values = _settings(os.path.join(base, file))
        for k, v in values.items():
            if v.lower().endswith(".vmx") and _key(v) not in names:
                found.append(v)
                prefix = k.rsplit(".", 1)[0]
                names[_key(v)] = values.get(prefix + ".DisplayName") or values.get(prefix + ".displayName") or ""
    for vmx in found:
        values = _settings(vmx) if os.path.isfile(vmx) else {}
        name = values.get("displayName") or names[_key(vmx)] or os.path.splitext(os.path.basename(vmx))[0]
        folder = os.path.dirname(vmx)
        disks = []
        for k, v in values.items():
            if re.fullmatch(r"(scsi|sata|nvme|ide)\d+:\d+\.fileName", k) and v.lower().endswith(".vmdk"):
                device = values.get(k[:-len("fileName")] + "deviceType", "")
                if "cdrom" not in device.lower():
                    disks += _vmdk_files(os.path.join(folder, v))
        machines.append(_machine("vmware", name, vmx, folder, disks))
    return usual


def _settings(path):
    """name = "value" lines, the way VMware writes its files."""
    found = {}
    for line in _path.read_text(path, 2**20).splitlines():
        m = re.match(r'\s*([\w.:-]+)\s*=\s*"(.*)"\s*$', line)
        if m:
            found[m.group(1)] = m.group(2)
    return found


def _vmdk_files(path):
    """A VMware disk can be split in pieces and has one more file per snapshot, all named after it."""
    folder, name = os.path.split(path)
    stem = re.sub(r"-\d{6}$", "", os.path.splitext(name)[0])
    pattern = re.compile(re.escape(stem) + r"(-\d{6})?(-s\d{3}|-f\d{3}|-flat)?\.vmdk", re.I)
    try:
        names = [n for n in os.listdir(folder) if pattern.fullmatch(n)]
    except OSError:
        names = []
    if not names:
        return [_disk(path)]
    return [_disk(os.path.join(folder, n), bool(re.search(r"-\d{6}", n))) for n in sorted(names)]


# ---------- WSL, Hyper-V, libvirt ----------

def _wsl(machines):
    """The WSL distributions, from the registry. Their disk is a file; WSL 1 keeps loose files instead."""
    default = _path.registry_values(winreg.HKEY_CURRENT_USER, LXSS).get("DefaultDistribution", "")
    for guid in _path.registry_keys(winreg.HKEY_CURRENT_USER, LXSS):
        values = _path.registry_values(winreg.HKEY_CURRENT_USER, LXSS + "\\" + guid)
        name, base = str(values.get("DistributionName", "")), str(values.get("BasePath", ""))
        if not name:
            continue
        base = base[4:] if base.startswith("\\\\?\\") else base
        version = values.get("Version", 2) if isinstance(values.get("Version", 2), int) else 2
        disks = [_disk(os.path.join(base, str(values.get("VhdFileName") or "ext4.vhdx")))] if version == 2 else []
        kind = "docker" if name.startswith("docker-desktop") else "wsl"
        machines.append(_machine(kind, name, "", base, disks, version=version, default=guid == default,
                                 base_exists=os.path.isdir(base)))


def _libvirt(machines):
    """Machines of libvirt (virt-manager, GNOME Boxes), from their descriptions, where they can be read."""
    for folder in (os.path.expanduser("~/.config/libvirt/qemu"), "/etc/libvirt/qemu"):
        for path in sorted(glob.glob(os.path.join(glob.escape(folder), "*.xml"))):
            root = _xml(path)
            if root is None or _tag(root) != "domain":
                continue
            disks = []
            for d in root.iter("disk"):
                source = d.find("source")
                if d.get("device", "disk") == "disk" and source is not None and source.get("file"):
                    disks.append(_disk(source.get("file")))
            name = (root.findtext("title") or root.findtext("name") or os.path.basename(path)).strip()
            boxes = any("gnome-boxes" in d["path"] for d in disks)
            machines.append(_machine("boxes" if boxes else "libvirt", name, path,
                                     os.path.dirname(disks[0]["path"]) if disks else "", disks))


def _loose(folders, linked):
    """Disk files in the usual folders that none of the machines found uses."""
    found, seen = [], set()
    for folder in folders:
        try:
            for top, subfolders, names in os.walk(folder):
                if top.count(os.sep) - folder.count(os.sep) >= 3:
                    subfolders[:] = []
                for name in names:
                    path = os.path.join(top, name)
                    key = _key(path)
                    if name.lower().endswith(DISKS) and key not in linked and key not in seen:
                        if re.search(r"-s\d{3}\.vmdk$|-f\d{3}\.vmdk$|-flat\.vmdk$", name, re.I):
                            continue  # a piece of a VMware disk, counted with it
                        seen.add(key)
                        hyperv = WINDOWS and any(_key(path).startswith(_key(h)) for h in HYPERV_DISKS)
                        found.append(dict(_disk(path), kind="hyperv" if hyperv else ""))
        except OSError:
            continue
    return sorted(found, key=lambda d: -d["size"])


def open_folder(folder):
    """Shows a folder in the file explorer, only if the last look found a machine or a disk in it."""
    with _lock:
        allowed = _key(folder) in _found
    return allowed and disk.open_folder(folder)


# ---------- in words ----------

KINDS = ("virtualbox", "vmware", "wsl", "docker", "hyperv", "libvirt", "boxes")


def tell(data, lang):
    machines, problems = [], []
    for m in sorted(data["machines"], key=lambda m: -m["total"]):
        lines = []
        missing = [d for d in m["disks"] if d["exists"] is False]
        if m["exists"] is None or any(d["exists"] is None for d in m["disks"]):
            lines.append(t(lang, "virtual.unreachable"))
        if m["exists"] is False or m.get("base_exists") is False:
            key = "virtual.problem.gone_" + m["kind"] if m["kind"] in ("wsl", "docker") else "virtual.problem.gone"
            problems.append(_problem(lang, "warning", key, name=m["name"], kind=t(lang, "virtual.kind." + m["kind"]),
                                     path=m["config"] or m["folder"]))
            lines.append(t(lang, "virtual.gone"))
        elif missing:
            problems.append(_problem(lang, "warning", "virtual.problem.missing_disk", name=m["name"],
                                     path=missing[0]["path"], kind=t(lang, "virtual.kind." + m["kind"])))
        base = [d for d in m["disks"] if not d["snapshot"]]
        snaps = [d for d in m["disks"] if d["snapshot"] and d["exists"]]
        disks = [{"path": d["path"], "size_text": size(d["size"], lang) if d["exists"] else t(lang, "virtual.no_file")}
                 for d in base]
        if snaps:
            lines.append(t(lang, "virtual.snapshots", n=len(snaps), size=size(sum(d["size"] for d in snaps), lang)))
        if m["others"] >= 2**20:
            lines.append(t(lang, "virtual.others", size=size(m["others"], lang)))
        if m["kind"] == "wsl" and m.get("version") == 1:
            lines.append(t(lang, "virtual.wsl1"))
        if m.get("default"):
            lines.append(t(lang, "virtual.default"))
        if any(d["size"] >= BIG for d in m["disks"]):
            problems.append(_problem(lang, "info", "virtual.problem.big", name=m["name"],
                                     size=size(max(d["size"] for d in m["disks"]), lang)))
        machines.append({"name": m["name"], "kind": t(lang, "virtual.kind." + m["kind"]), "folder": m["folder"],
                         "config": m["config"], "size_text": size(m["total"], lang), "disks": disks, "lines": lines,
                         "how": t(lang, "virtual.how." + m["kind"], name=m["name"]), "exists": m["exists"]})
    loose = []
    for d in data["loose"]:
        key = "virtual.loose.hyperv" if d["kind"] == "hyperv" else "virtual.loose.other"
        loose.append({"path": d["path"], "folder": os.path.dirname(d["path"]), "size_text": size(d["size"], lang),
                      "text": t(lang, key)})
    loose_total = sum(d["size"] for d in data["loose"] if d["kind"] != "hyperv")
    if loose_total:
        n = sum(d["kind"] != "hyperv" for d in data["loose"])
        problems.append(_problem(lang, "warning", "virtual.problem.loose" + ("_one" if n == 1 else ""), n=n,
                                 size=size(loose_total, lang)))
    total = sum(m["total"] for m in data["machines"]) or sum(d["size"] for d in data["loose"])
    n = len(machines)
    if not n and not loose:
        headline = t(lang, "virtual.headline.none")
    elif n:
        headline = t(lang, "virtual.headline.one" if n == 1 else "virtual.headline.many", n=n, size=size(total, lang))
    else:
        headline = t(lang, "virtual.headline.loose", size=size(total, lang))
    notes = [t(lang, "virtual.note.grow"), t(lang, "virtual.note.never")]
    if data["hyperv"]:
        notes.append(t(lang, "virtual.note.hyperv"))
    if data["private"]:
        notes.append(t(lang, "virtual.note.private", path=data["private"]))
    notes.append(t(lang, "virtual.note." + data["system"]))
    problems.sort(key=lambda p: ("warning", "info").index(p["level"]))
    return {"headline": headline, "total": size(total, lang), "machines": machines, "loose": loose,
            "problems": problems, "notes": notes, "places": data["places"]}


def _problem(lang, level, key, **values):
    return {"level": level, "title": t(lang, key, **values), "detail": t(lang, key + ".detail", **values)}


def show(told, lang, everything):
    print(bold(told["headline"]))
    for p in told["problems"]:
        if p["level"] != "info" or everything:
            paragraph(("!  " if p["level"] == "warning" else "-  ") + p["title"])
            if everything:
                paragraph(p["detail"], 3)
    for m in told["machines"]:
        print(f"\n{m['size_text']:>9}  {bold(m['name'])}  ({m['kind']})")
        if everything:
            for d in m["disks"]:
                paragraph(f"{d['size_text']}  {d['path']}", 11)
            for line in m["lines"] + [m["how"]]:
                paragraph(line, 11)
    if told["loose"]:
        print()
        paragraph(bold(t(lang, "virtual.loose_title")))
        for d in told["loose"]:
            paragraph(f"{d['size_text']:>9}  {d['path']}")
    print()
    for note in told["notes"]:
        paragraph(note)
    if not everything and told["machines"]:
        paragraph(t(lang, "virtual.cli.more"))
