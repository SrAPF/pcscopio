"""A made-up computer, with a monitor and a disk shaped like the real ones."""
import time

from pcscopio.catalog import catalog
from pcscopio.disk import Folders, Node

MB, GB = 2**20, 2**30

# executable, processes, MB of memory, % of processor, opened by
PROGRAMS = [
    ("firefox.exe", 14, 2150, 3.1, "explorer.exe"), ("Code.exe", 11, 1240, 1.4, "explorer.exe"),
    ("Spotify.exe", 6, 480, .6, "explorer.exe"), ("Discord.exe", 6, 430, .4, "explorer.exe"),
    ("svchost.exe", 78, 910, .5, "services.exe"), ("MsMpEng.exe", 1, 270, .3, "services.exe"),
    ("explorer.exe", 2, 210, .2, None), ("MemCompression", 1, 320, 0, "System"), ("dwm.exe", 1, 160, .9, "winlogon.exe"),
    ("SearchIndexer.exe", 3, 95, 0, "services.exe"), ("steam.exe", 7, 390, .2, "explorer.exe"),
    ("OneDrive.exe", 1, 120, 0, "explorer.exe"), ("nvcontainer.exe", 4, 140, .1, "services.exe"),
    ("msedgewebview2.exe", 6, 260, .1, "explorer.exe"), ("RuntimeBroker.exe", 9, 85, 0, "svchost.exe"),
    ("LogiOptions.exe", 2, 75, 0, "explorer.exe"), ("WhatsApp.exe", 2, 240, .1, "svchost.exe"),
    ("StartMenuExperienceHost.exe", 1, 60, 0, "svchost.exe"), ("PhotoSync.exe", 1, 110, .1, "explorer.exe"),
    ("System", 1, 4, .3, None), ("services.exe", 1, 9, 0, None), ("winlogon.exe", 1, 6, 0, None),
    ("spoolsv.exe", 1, 12, 0, "services.exe"), ("audiodg.exe", 1, 18, .2, "svchost.exe"),
]

DESTINATIONS = {
    "firefox.exe": [("Cloudflare, Inc.", "US", 6, 443), ("Wikimedia Foundation Inc.", "NL", 2, 443),
                    ("Hetzner Online GmbH", "DE", 1, 443)],
    "Spotify.exe": [("Google LLC", "BE", 3, 443)],
    "Discord.exe": [("Cloudflare, Inc.", "US", 2, 443)],
    "steam.exe": [("Valve Corporation", "SE", 1, 443)],
    "svchost.exe": [("Microsoft Corporation", "IE", 2, 443)],
    "WhatsApp.exe": [("Facebook, Inc.", "ES", 1, 5222)],
}

# Folders with what they hold directly, in GB
FOLDERS = {
    "Windows": 3, "Windows/WinSxS": 11, "Windows/System32": 9, "Windows/Installer": 4,
    "Program Files": 12, "Program Files/Adobe": 6, "Program Files (x86)/Steam/steamapps": 118,
    "ProgramData": 7, "Users/alex/Documents": 14, "Users/alex/Pictures": 46, "Users/alex/Videos": 61,
    "Users/alex/Music": 8, "Users/alex/Downloads": 9, "Users/alex/OneDrive": 12,
    "Users/alex/AppData/Local": 6, "Users/alex/AppData/Local/Temp": 3.4,
    "Users/alex/AppData/Local/NVIDIA/DXCache": 5.2, "Users/alex/AppData/Local/pip/cache": 1.6,
    "Users/alex/AppData/Local/Google/Chrome/User Data/Default/Cache": 1.1, "Users/alex/AppData/Local/Packages": 8,
    "Users/alex/AppData/Roaming": 5, "$Recycle.Bin": 2.7, "Projects": 9, "Recovery": 1,
}
FILES = [
    (18.4, "Users/alex/Videos", "summer-2025.mp4"), (12.9, "", "hiberfil.sys"), (9.6, "", "pagefile.sys"),
    (5.8, "Users/alex/Downloads", "ubuntu-24.04-desktop-amd64.iso"), (4.1, "Users/alex/Videos", "birthday.mov"),
]


class Monitor:
    def __init__(self):
        groups, names = {}, {}
        for executable, count, memory, cpu, _ in PROGRAMS:
            entry = catalog().find(executable)
            names[executable] = key = entry["id"] if entry else "?" + executable.lower()
            groups[key] = {
                "id": key, "entry": entry, "executables": [executable], "paths": [], "pids": list(range(count)),
                "parents": [], "cpu": cpu, "memory": memory * MB, "started": time.time() - 3 * 3600, "services": [],
                "misplaced": [], "description": "" if entry else "Photo Sync", "company": "" if entry else "Acme Labs"}
        for executable, *_, parent in PROGRAMS:
            if parent:
                groups[names[executable]]["parents"] = [names[parent]]
        groups[names["firefox.exe"]]["paths"] = ["C:\\Program Files\\Mozilla Firefox\\firefox.exe"]
        self._groups, self._names = groups, names

    def programs(self):
        return {"groups": self._groups, "by_pid": {}}

    def connections(self):
        return {"ownerless": 0, "programs": [{"group": self._groups[self._names[executable]], "destinations": [
            {"kind": "internet", "company": company, "country": country, "count": count, "ips": [], "ports": [port]}
            for company, country, count, port in destinations]} for executable, destinations in DESTINATIONS.items()]}

    def status(self):
        total = 16 * GB - 310 * MB  # what the graphics keep
        used = round(total * .62)
        return {"memory": {"total": total, "used": used, "percent": 62.0}, "cpu": 9.0, "disks": disks(),
                "uptime": 3 * 3600 + 900, "battery": None, "groups": self._groups}


def disks():
    return [{"name": "C:", "total": 476 * GB, "free": 41 * GB}, {"name": "D:", "total": 931 * GB, "free": 512 * GB}]


def internet():
    for step, detail in (("computer", {}), ("router", {"ip": "192.168.1.1"}), ("exit", {"ms": 14})):
        yield {"step": step, "ok": True, "detail": detail}
    yield {"step": "dns", "ok": False, "detail": {"another_answers": True}}
    yield {"step": "web", "ok": False, "detail": {"reason": "no_answer"}}
    yield {"verdict": "your_dns"}


def fill(scan):
    """Puts the made-up folders into a scan that has finished looking at an empty folder."""
    known = scan._known = Folders("windows")
    scan.path, scan.root, scan.files = "C:\\", Node("C:\\", None, None), 412803
    scan.usage = lambda: type("Usage", (), {"used": scan.root.size})
    for path, size in [*FOLDERS.items(), *((path, size) for size, path, _ in FILES)]:
        node, parts = scan.root, path.split("/") if path else []
        for i, name in enumerate(parts):
            if name not in node.children:
                node.children[name] = Node(name, node, known.folder([p.lower() for p in parts[:i + 1]]))
            node = node.children[name]
        size = round(size * GB)
        node.loose += size
        if node.cleanable and path in FOLDERS:
            scan.cleanable.setdefault(node.cleanable["id"], [node.cleanable, 0])[1] += size
        while node:
            node.size += size
            node = node.parent
    scan.biggest = [(round(size * GB), i, tuple(path.split("/")) if path else (), name)
                    for i, (size, path, name) in enumerate(FILES)]
    return scan
