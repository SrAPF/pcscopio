"""Possible duplicates: files that look repeated. It never opens a file: it only compares names, sizes and dates."""
import os
import re
import stat
import threading
import time

from . import disk
from . import _knownfolders as known
from .console import bold, paragraph
from .monitor import WINDOWS
from .texts import number, size, t

MINIMUM = 2**20      # smaller files hardly free any space
LIMIT = 60           # seconds of looking at most, so it never keeps the disk busy for long
THREADS = 4
KEPT = 200           # groups sent to the page; the totals count all of them
HIDDEN = 0x2 | 0x4   # hidden and system files
# A folder holding these is a program or a project: its copies are there on purpose and must stay together.
PROGRAM_PARTS = (".dll", ".so", ".pyd", ".dylib", ".sys")
PROGRAM_MARKS = {".git", "pyvenv.cfg", "package.json", "cargo.toml", "go.mod"}
# Programs that work from their own folder; only installers in Downloads are worth comparing.
RUNNABLE = (".exe", ".com", ".scr")
SKIPPED = {"node_modules", "__pycache__", "site-packages", "dist-packages", "$recycle.bin", "system volume information",
           "appdata", "snap", "windowsapps"}
# What Windows, macOS, Linux, browsers and cloud folders add to the name of a copy.
COPY_MARKS = re.compile(
    r"\s*\(\d+\)$"
    r"|\s*-\s*(copy|copia|kopie|copie)(\s*\(\d+\))?$"
    r"|\s+(copy|copia)(\s+\d+)?$"
    r"|\s*\((copy|copia|another copy|otra copia|\d+\s*(st|nd|rd|th) copy|\d+\.?ª? copia"
    r"|[^()]*conflicted copy[^()]*|[^()]*copia en conflicto[^()]*)\)$")
COPY_OF = re.compile(r"^(copy of|copia de)\s+")

_found = set()  # folders shown in the last look: the only ones the page may ask to open
_lock = threading.Lock()


def look(roots=None, minimum=MINIMUM, limit=LIMIT):
    roots = _roots() if roots is None else roots
    walk = _Walk(minimum, limit)
    began = time.monotonic()
    walk.run(roots)
    groups = _groups(walk.files)
    groups.sort(key=lambda g: (-g["size"] * (len(g["files"]) - 1), g["files"][0]["name"].lower()))
    with _lock:
        _found.clear()
        _found.update(f["folder"] for g in groups[:KEPT] for f in g["files"])
    return {"system": "windows" if WINDOWS else "linux", "roots": [_shown(r) for r in roots], "files": walk.count,
            "minimum": minimum, "denied": walk.denied, "programs": walk.programs, "cloud": walk.cloud,
            "stopped": walk.stopped, "seconds": round(time.monotonic() - began, 1),
            "total": len(groups), "free": sum(g["size"] * (len(g["files"]) - 1) for g in groups),
            "pairs": _pairs(groups), "groups": groups[:KEPT]}


def _roots():
    """The person's own folders, without one inside another."""
    if WINDOWS:
        found = [known.known_folder(g) for g in (known.DOCUMENTS, known.PICTURES, known.VIDEOS, known.MUSIC,
                                                  known.DOWNLOADS, known.DESKTOP)]
        found += [os.environ.get(v, "") for v in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial")]
    else:
        found = [os.path.expanduser("~")]
    found = sorted({os.path.normpath(f) for f in found if f and os.path.isdir(f)}, key=len)
    roots = []
    for folder in found:
        if not any(_inside(folder, r) for r in roots):
            roots.append(folder)
    return roots


def _inside(path, folder):
    path, folder = os.path.normcase(path), os.path.normcase(folder)
    return path == folder or path.startswith(folder.rstrip(os.sep) + os.sep)


def _shown(path):
    return path[4:] if path.startswith("\\\\?\\") else path


class _Walk:
    """Walks folders with a few threads, keeping only the name, size and date of the big files."""

    def __init__(self, minimum, limit):
        self.minimum, self.deadline = minimum, time.monotonic() + limit
        self.files, self.count, self.denied, self.programs, self.cloud = [], 0, 0, 0, 0
        self.stopped = False
        self._seen = set()     # on Linux, files with several names
        self._pending, self._active = [], 0
        self._lock = threading.Condition()

    def run(self, roots):
        for root in roots:
            try:
                device = os.stat(root).st_dev
            except OSError:
                self.denied += 1
                continue
            # With this prefix Windows accepts paths longer than 260 characters.
            installers = WINDOWS and _inside(root, known.known_folder(known.DOWNLOADS) or "?")
            self._pending.append(("\\\\?\\" + os.path.abspath(root) if WINDOWS else root, device, installers))
        threads = [threading.Thread(target=self._work, daemon=True) for _ in range(THREADS)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

    def _work(self):
        while True:
            with self._lock:
                while not self._pending and self._active:
                    self._lock.wait()
                if self._pending and time.monotonic() > self.deadline:
                    self.stopped = True
                    self._pending.clear()
                if not self._pending:
                    self._lock.notify_all()
                    return
                path, device, installers = self._pending.pop()
                self._active += 1
            found = ([], [], 1, 0, 0)
            try:
                found = self._read(path, device, installers)
            finally:
                with self._lock:
                    self._active -= 1
                    folders, files, errors, program, cloud = found
                    self._pending += folders
                    self.denied += errors
                    self.programs += program
                    self.cloud += cloud
                    for file in files:
                        key = file.pop()
                        if key and key in self._seen:
                            continue
                        if key:
                            self._seen.add(key)
                        self.files.append(tuple(file))
                    self.count += len(files)
                    self._lock.notify_all()

    def _read(self, path, device, installers):
        """(folders, files, errors, 1 if it is a program, files only in the cloud)"""
        try:
            with os.scandir(path) as listing:
                entries = list(listing)
        except OSError:
            return [], [], 1, 0, 0
        if any(e.name.lower() in PROGRAM_MARKS or e.name.lower().endswith(PROGRAM_PARTS) for e in entries):
            return [], [], 0, 1, 0
        folders, files, errors, cloud = [], [], 0, 0
        shown = _shown(path)
        for e in entries:
            try:
                s = e.stat(follow_symlinks=False)
            except OSError:
                errors += 1
                continue
            if stat.S_ISLNK(s.st_mode) or getattr(s, "st_reparse_tag", 0) in (disk.SYMLINK, disk.JUNCTION):
                continue
            if e.name.startswith(".") or getattr(s, "st_file_attributes", 0) & HIDDEN:
                continue
            if stat.S_ISDIR(s.st_mode):
                if e.name.lower() not in SKIPPED and (WINDOWS or s.st_dev == device):
                    folders.append((os.path.join(path, e.name), device, installers))
            elif WINDOWS and s.st_file_attributes & disk.IN_THE_CLOUD:
                cloud += 1
            elif stat.S_ISREG(s.st_mode) and s.st_size >= self.minimum and (
                    installers or not e.name.lower().endswith(RUNNABLE)):
                key = (s.st_dev, s.st_ino) if not WINDOWS and s.st_nlink > 1 else None
                files.append([s.st_size, e.name, shown, s.st_mtime, key])
        return folders, files, errors, 0, cloud


def plain_name(name):
    """'Photo - copia (2).JPG' -> 'photo.jpg': the name without what copying adds to it."""
    stem, extension = os.path.splitext(name.lower())
    stem = COPY_OF.sub("", stem.strip())
    while True:
        shorter = COPY_MARKS.sub("", stem).strip()
        if shorter == stem or not shorter:
            break
        stem = shorter
    return stem + extension


def _groups(files):
    """Files joined when they have the same size and either almost the same name or the same date."""
    by_size = {}
    for file in files:
        by_size.setdefault(file[0], []).append(file)
    groups = []
    for length, same in by_size.items():
        if len(same) < 2:
            continue
        parent = list(range(len(same)))

        def root(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        def join(i, j, why):
            parent[root(i)] = root(j)
            links.append((i, why))

        links, names, dates = [], {}, {}
        for i, file in enumerate(same):
            j = names.setdefault(plain_name(file[1]), i)
            if j != i:
                join(i, j, "name")
            # Files made together in one folder, such as the two channels of a recording, share size and date
            # too: the date only joins files in different folders.
            earlier = dates.setdefault(int(file[3]), [])
            j = next((k for k in earlier if same[k][2] != file[2]), None)
            if j is not None:
                join(i, j, "date")
            earlier.append(i)
        together, reasons = {}, {}
        for i in range(len(same)):
            together.setdefault(root(i), []).append(same[i])
        for i, why in links:
            reasons.setdefault(root(i), set()).add(why)
        for top, members in together.items():
            if len(members) > 1:
                members.sort(key=lambda f: (f[3], f[2].lower(), f[1].lower()))
                groups.append({"size": length, "why": sorted(reasons[top]),
                               "files": [{"name": n, "folder": d, "modified": m} for _, n, d, m in members]})
    return groups


def _pairs(groups):
    """Two folders sharing many look-alike files: perhaps a whole folder was copied."""
    pairs = {}
    for g in groups:
        folders = sorted({f["folder"] for f in g["files"]})
        if len(folders) == 2:
            pair = pairs.setdefault(tuple(folders), {"folders": folders, "count": 0, "free": 0})
            pair["count"] += 1
            pair["free"] += g["size"] * (len(g["files"]) - 1)
    return sorted((p for p in pairs.values() if p["count"] >= 3), key=lambda p: -p["free"])[:5]


def open_folder(folder):
    """Shows a folder in the file explorer, only if the last look found something in it."""
    with _lock:
        allowed = folder in _found
    return allowed and disk.open_folder(folder)


# ---------- in words ----------

def _date(seconds, lang):
    return time.strftime("%d/%m/%Y %H:%M" if lang == "es" else "%Y-%m-%d %H:%M", time.localtime(seconds))


def tell(data, lang):
    free = size(data["free"], lang)
    if not data["total"]:
        headline = t(lang, "duplicates.headline.none")
    else:
        headline = t(lang, "duplicates.headline.some", size=free)
    summary = t(lang, "duplicates.summary", files=number(data["files"], lang), minimum=size(data["minimum"], lang),
                folders=len(data["roots"]))
    if data["total"]:
        summary += " " + t(lang, "duplicates.found.one" if data["total"] == 1 else "duplicates.found.many",
                           n=number(data["total"], lang))
    groups = []
    for g in data["groups"]:
        count = len(g["files"])
        why = "both" if len(g["why"]) == 2 else g["why"][0]
        groups.append({
            "name": g["files"][0]["name"], "size_text": size(g["size"], lang),
            "free": g["size"] * (count - 1), "free_text": size(g["size"] * (count - 1), lang),
            "count_text": t(lang, "duplicates.copies", n=count, size=size(g["size"], lang)),
            "why": t(lang, "duplicates.why." + why),
            "files": [{"name": f["name"], "folder": f["folder"], "modified_text": _date(f["modified"], lang)}
                      for f in g["files"]]})
    pairs = [{"folders": p["folders"], "text": t(lang, "duplicates.pair", n=number(p["count"], lang),
                                                 size=size(p["free"], lang))} for p in data["pairs"]]
    notes = []
    if data["stopped"]:
        notes.append(t(lang, "duplicates.note.stopped", seconds=LIMIT))
    if data["programs"]:
        notes.append(t(lang, "duplicates.note.programs", n=number(data["programs"], lang)))
    if data["cloud"]:
        notes.append(t(lang, "duplicates.note.cloud", n=number(data["cloud"], lang)))
    if data["denied"]:
        notes.append(t(lang, "duplicates.note.denied", n=number(data["denied"], lang)))
    notes.append(t(lang, "duplicates.note." + data["system"]))
    if data["total"] > len(groups):
        notes.append(t(lang, "duplicates.note.more", n=number(len(groups), lang), total=number(data["total"], lang)))
    return {"headline": headline, "summary": summary, "found": bool(data["total"]),
            "free_text": free, "how": t(lang, "duplicates.how." + data["system"]), "roots": data["roots"],
            "pairs": pairs, "groups": groups, "notes": notes}


def show(told, lang, everything):
    print(bold(told["headline"]))
    paragraph(told["summary"])
    if told["found"]:
        print()
        paragraph(t(lang, "duplicates.honest"))
        paragraph(told["how"])
    for p in told["pairs"]:
        print()
        paragraph(p["text"])
        for folder in p["folders"]:
            print("    " + folder)
    for g in told["groups"] if everything else told["groups"][:15]:
        print(f"\n{g['free_text']:>8}  {bold(g['name'])}  ({g['count_text']})")
        paragraph(g["why"], 10)
        for f in g["files"]:
            print(f"          {os.path.join(f['folder'], f['name'])}  ({f['modified_text']})")
    print()
    for note in told["notes"]:
        paragraph(note)
    if not everything and len(told["groups"]) > 15:
        paragraph(t(lang, "duplicates.cli.more"))
