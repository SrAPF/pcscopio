"""What grew? The folders with the most new or changed files in the last days. It only reads the list of files,
never what is inside them, and keeps the answer only in memory until the next look."""
import collections
import functools
import json
import os
import stat
import threading
import time

from . import disk
from . import _knownfolders as known
from .catalog import catalog
from .console import bold, paragraph
from .monitor import WINDOWS
from .texts import DATA, number, percent, size, t

DAYS = 7
LIMIT = 20           # seconds of looking at most, so the disk is never kept busy for long
THREADS = 4
MINIMUM = 25 * 2**20  # a folder that grew less is not worth a line
SHOWN = 15
# Folders that are one thing: what grows inside them is told as theirs, not split into their subfolders.
UNITS = {"onedrive", "games", "virtual-machines", "wsl", "docker", "node-modules", "git", "windows-update", "iphone",
         "downloads"}

_found = set()  # folders of the last answer: the only ones the page may ask to open
_lock = threading.Lock()


def look(roots=None, days=DAYS, limit=LIMIT):
    roots = _roots() if roots is None else roots
    walk = _Walk(time.time() - days * 86400, limit)
    began = time.monotonic()
    walk.run(roots)
    rows = _rows(walk, roots)
    with _lock:
        _found.clear()
        _found.update(r["path"] for r in rows)
    return {"system": "windows" if WINDOWS else "linux", "days": days, "limit": limit, "roots": roots,
            "seconds": round(time.monotonic() - began, 1), "stopped": walk.stopped, "files": walk.files,
            "folders": walk.folders, "denied": walk.denied, "recent_files": walk.recent_files,
            "recent": walk.total[0], "new": walk.total[1] if WINDOWS else None, "rows": rows}


def _roots():
    """The person's folder and the shared places where programs keep their data, on the system disk only."""
    home = os.path.expanduser("~")
    if WINDOWS:
        drive = os.path.splitdrive(home)[0].lower()
        found = [home, os.environ.get("LOCALAPPDATA", ""), os.environ.get("APPDATA", ""),
                 os.environ.get("ProgramData", ""), os.path.join(os.environ.get("SystemRoot", ""),
                                                                  "SoftwareDistribution")]
        found += [known.known_folder(g) for g in (known.DOWNLOADS, known.DOCUMENTS, known.DESKTOP, known.PICTURES,
                                                   known.VIDEOS, known.MUSIC)]
        found = [f for f in found if f and os.path.splitdrive(f)[0].lower() == drive]
    else:
        found = [home, "/var/log", "/var/cache"]
    found = sorted({os.path.normpath(f) for f in found if f and os.path.isdir(f) and os.access(f, os.R_OK)}, key=len)
    roots = []
    for folder in found:
        if not any(_inside(folder, r) for r in roots):
            roots.append(folder)
    return roots


def _inside(path, folder):
    path, folder = os.path.normcase(path), os.path.normcase(folder)
    return path == folder or path.startswith(folder.rstrip(os.sep) + os.sep)


class _Walk:
    """Walks the folders, wide before deep, adding up the files changed since a moment, folder by folder."""

    def __init__(self, since, limit):
        self.since, self.deadline = since, time.monotonic() + limit
        self.own = {}           # (root, *folders) -> [bytes, new bytes, (biggest size, name, new)]
        self.total = [0, 0]
        self.files = self.folders = self.denied = self.recent_files = 0
        self.stopped = False
        self._seen = set()      # Linux: files with several names count once
        self._queue = collections.deque()
        self._active = 0
        self._lock = threading.Condition()

    def run(self, roots):
        for i, root in enumerate(roots):
            try:
                device = os.stat(root).st_dev
            except OSError:
                continue
            # With this prefix Windows accepts paths longer than 260 characters.
            self._queue.append(("\\\\?\\" + os.path.abspath(root) if WINDOWS else root, (i,), device))
        threads = [threading.Thread(target=self._work, daemon=True) for _ in range(THREADS)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

    def _work(self):
        while True:
            with self._lock:
                while not self._queue and self._active:
                    self._lock.wait(0.5)
                if not self._queue:
                    return
                if time.monotonic() > self.deadline:
                    self.stopped = True
                    self._queue.clear()
                    return
                path, key, device = self._queue.popleft()
                self._active += 1
            found = None
            try:
                found = self._read(path, device)
            finally:
                with self._lock:
                    self._active -= 1
                    if found:
                        self._record(path, key, device, *found)
                    self._lock.notify_all()

    def _read(self, path, device):
        folders, recent, files, errors = [], [], 0, 0
        try:
            with os.scandir(path) as entries:
                for e in entries:
                    try:
                        s = e.stat(follow_symlinks=False)
                        if stat.S_ISLNK(s.st_mode) or getattr(s, "st_reparse_tag", 0) in (disk.SYMLINK, disk.JUNCTION):
                            continue
                        if stat.S_ISDIR(s.st_mode):
                            if WINDOWS or s.st_dev == device:
                                folders.append(e.name)
                            continue
                        if not stat.S_ISREG(s.st_mode):
                            continue
                        files += 1
                        if WINDOWS:
                            if s.st_file_attributes & disk.IN_THE_CLOUD:
                                continue
                            # Windows keeps the moment a file was made: a copied file keeps its old change date.
                            made = getattr(s, "st_birthtime", s.st_ctime)
                            if max(s.st_mtime, made) >= self.since:
                                recent.append((s.st_size, e.name, made >= self.since, None))
                        elif max(s.st_mtime, s.st_ctime) >= self.since:
                            key = (s.st_dev, s.st_ino) if s.st_nlink > 1 else None
                            recent.append((s.st_blocks * 512, e.name, False, key))
                    except OSError:
                        errors += 1
        except OSError:
            errors += 1
        return folders, recent, files, errors

    def _record(self, path, key, device, folders, recent, files, errors):
        self.denied += errors
        self.files += files
        self.folders += 1
        for length, name, new, link in recent:
            if link:
                if link in self._seen:
                    continue
                self._seen.add(link)
            own = self.own.setdefault(key, [0, 0, (0, "", False)])
            own[0] += length
            own[1] += length if new else 0
            own[2] = max(own[2], (length, name, new))
            self.total[0] += length
            self.total[1] += length if new else 0
            self.recent_files += 1
        if not self.stopped:
            self._queue.extend((os.path.join(path, name), key + (name,), device) for name in folders)


def _rows(walk, roots):
    """The folders worth a line: a folder that grew is followed down while one part of it holds the growth."""
    totals, children = {}, collections.defaultdict(set)
    for key, (length, new, biggest) in walk.own.items():
        for depth in range(1, len(key) + 1):
            part = key[:depth]
            node = totals.setdefault(part, [0, 0, (0, "", False)])
            node[0] += length
            node[1] += new
            node[2] = max(node[2], biggest)
            if depth > 1:
                children[key[:depth - 1]].add(part)
    folders = disk.known_folders()
    downloads = os.path.normcase(known.known_folder(known.DOWNLOADS)) if WINDOWS else ""

    def entry_of(key):
        path = os.path.join(roots[key[0]], *key[1:])
        if downloads and os.path.normcase(path) == downloads:
            return path, _entries()["downloads"]
        parts = [p for p in os.path.splitdrive(path)[1].replace("\\", "/").lower().split("/") if p]
        return path, folders.folder(parts) if parts else None

    rows = []

    def pick(key, inside):
        path, entry = entry_of(key)
        length, new, biggest = totals[key]
        here = entry or inside
        big = [] if entry and (entry.get("recoverable") or entry["id"] in UNITS) else \
            sorted((c for c in children[key] if totals[c][0] >= MINIMUM), key=lambda c: -totals[c][0])
        taken = [0, 0]
        for child in big:
            got = pick(child, here)
            taken[0] += got[0]
            taken[1] += got[1]
        if not big or length - taken[0] >= MINIMUM:
            rows.append({"path": path, "shown": _shown(path), "size": length - taken[0],
                         "new": new - taken[1] if WINDOWS else None, "rest": bool(big),
                         "entry": entry["id"] if entry else "", "inside": inside["id"] if inside and not entry else "",
                         "program": "" if here else _program(key[-1] if len(key) > 1 else ""),
                         "biggest": None if big else {"name": biggest[1], "size": biggest[0],
                                                      "new": biggest[2] if WINDOWS else None}})
            return [length, new]
        return taken

    for i in range(len(roots)):
        if (i,) in totals:
            pick((i,), None)
    rows = [r for r in rows if r["size"] >= MINIMUM]
    rows.sort(key=lambda r: -r["size"])
    return rows[:SHOWN]


def _program(name):
    """A program from the catalogue whose name the folder carries, such as AppData/Local/Spotify."""
    if not name:
        return ""
    entry = catalog().find(name + ".exe") or catalog().find(name)
    return entry["id"] if entry else ""


def _shown(path):
    home = os.path.expanduser("~")
    return "~" + path[len(home):] if _inside(path, home) else path


def open_folder(folder):
    """Shows a folder in the file explorer, only if the last answer listed it."""
    with _lock:
        allowed = folder in _found
    return allowed and disk.open_folder(folder)


# ---------- in words ----------

@functools.lru_cache(None)
def _entries():
    """The folder list of the disk screen, by id."""
    return {e["id"]: e for e in json.loads((DATA / "folders.json").read_text("utf-8"))}


def tell(data, lang):
    entries = _entries()
    total = data["recent"]
    rows = []
    for r in data["rows"]:
        entry, inside = entries.get(r["entry"]), entries.get(r["inside"])
        program = catalog().entries.get(r["program"]) if r["program"] else None
        name = os.path.basename(r["path"].rstrip("\\/")) or r["path"]
        if entry:
            label, what = entry["name"][lang], entry["what"][lang]
        elif inside:
            label, what = name, t(lang, "folder.inside", name=inside["name"][lang], what=inside["what"][lang])
        elif program:
            label, what = name, t(lang, "grown.program", name=program["name"][lang], what=program["what"][lang])
        else:
            label, what = name, t(lang, "folder.unknown_folder")
        if r["rest"]:
            label = t(lang, "grown.rest", name=label)
        kind = (entry or inside or {}).get("kind")
        can = t(lang, "folder." + kind) if kind else t(lang, "folder.unknown")
        how = (entry or inside or {}).get("how")
        if how:
            can += " " + how[lang]
        split = ""
        if r["new"] is not None:
            which = "new" if r["new"] == r["size"] else "changed" if not r["new"] else "both"
            split = t(lang, "grown.split." + which, new=size(r["new"], lang), changed=size(r["size"] - r["new"], lang))
        biggest = ""
        b = r["biggest"]
        if b and b["name"] and b["size"] >= MINIMUM:
            key = "grown.biggest" if b["new"] is None else "grown.biggest.new" if b["new"] else "grown.biggest.changed"
            biggest = t(lang, key, name=b["name"], size=size(b["size"], lang))
        rows.append({"path": r["path"], "shown": r["shown"], "label": label, "what": what, "can": can,
                     "size": r["size"], "size_text": size(r["size"], lang),
                     "share": percent(r["size"] * 100 / total, lang) if total else "",
                     "split": split, "biggest": biggest, "kind": kind or "unknown"})
    if not rows:
        headline = t(lang, "grown.headline.none", days=data["days"])
    else:
        headline = t(lang, "grown.headline.some", size=size(total, lang), days=data["days"], top=rows[0]["label"])
    summary = t(lang, "grown.summary", files=number(data["files"], lang), seconds=number(data["seconds"], lang, 1),
                recent=number(data["recent_files"], lang), size=size(total, lang), days=data["days"])
    if data["new"] is not None and total:
        summary += " " + t(lang, "grown.summary.split", new=size(data["new"], lang),
                           changed=size(total - data["new"], lang))
    notes = []
    if data["stopped"]:
        notes.append(t(lang, "grown.note.stopped", seconds=data["limit"]))
    if data["denied"]:
        notes.append(t(lang, "grown.note.denied", n=number(data["denied"], lang)))
    notes += [t(lang, "grown.note.whole"), t(lang, "grown.note." + data["system"]), t(lang, "grown.note.kept")]
    shown = sum(r["size"] for r in data["rows"])
    if total - shown >= MINIMUM:
        notes.append(t(lang, "grown.note.others", size=size(total - shown, lang)))
    return {"headline": headline, "summary": summary, "found": bool(rows), "rows": rows, "notes": notes,
            "roots": [_shown(r) for r in data["roots"]], "stopped": data["stopped"]}


def show(told, lang, everything):
    print(bold(told["headline"]))
    paragraph(told["summary"])
    for r in told["rows"]:
        print(f"\n{r['size_text']:>9}  {bold(r['label'])}")
        paragraph(r["shown"], 11)
        if everything:
            for text in (r["split"], r["biggest"], r["what"], r["can"]):
                if text:
                    paragraph(text, 11)
    print()
    for note in told["notes"]:
        paragraph(note)
    if not everything and told["rows"]:
        paragraph(t(lang, "grown.cli.more"))
