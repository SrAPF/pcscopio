"""What takes up space? Walks a disk adding up sizes. It never opens, moves or deletes a file."""
import fnmatch
import functools
import heapq
import json
import os
import shutil
import stat
import subprocess
import threading
import time

import psutil

from .monitor import WINDOWS
from .texts import DATA

THREADS = 6
BIGGEST = 20
# Links that lead to another folder: following them would count the same thing twice.
SYMLINK, JUNCTION = 0xA000000C, 0xA0000003
# Files from OneDrive and the like that show up in the folder but only exist in the cloud.
IN_THE_CLOUD = 0x1000 | 0x400000


class Folders:
    """What we know about folders and files, taken from data/folders.json."""

    def __init__(self, system):
        self._by_name, self._wildcards, self._files = {}, [], []
        for entry in json.loads((DATA / "folders.json").read_text("utf-8")):
            for pattern in entry.get(system, []):
                parts = pattern.lower().split("/")
                if entry.get("is_file"):
                    self._files.append((parts[-1], entry))
                elif "*" in parts[-1]:
                    self._wildcards.append((parts, entry))
                else:
                    self._by_name.setdefault(parts[-1], []).append((parts, entry))

    def folder(self, parts):
        """parts: the path from the root of the disk, in lower case."""
        for pattern, entry in self._by_name.get(parts[-1], ()):
            if self._matches(pattern, parts):
                return entry
        for pattern, entry in self._wildcards:
            if self._matches(pattern, parts):
                return entry
        return None

    def file(self, name):
        for pattern, entry in self._files:
            if fnmatch.fnmatchcase(name.lower(), pattern):
                return entry
        return None

    @staticmethod
    def _matches(pattern, parts):
        if pattern[0] == "**":
            pattern = pattern[1:]
            parts = parts[-len(pattern):]
        return len(pattern) == len(parts) and all(map(fnmatch.fnmatchcase, parts, pattern))


@functools.lru_cache(None)
def known_folders(system="windows" if WINDOWS else "linux"):
    return Folders(system)


class Node:
    """A folder. "size" includes everything inside; "loose" is just its own files."""
    __slots__ = ("name", "parent", "children", "size", "loose", "entry", "cleanable")

    def __init__(self, name, parent, entry):
        self.name, self.parent, self.entry = name, parent, entry
        self.children, self.size, self.loose = {}, 0, 0
        # Inside something that can be cleaned, everything counts for the outer folder.
        self.cleanable = (parent.cleanable if parent else None) or (
            entry if entry and entry.get("recoverable") else None)


class Scan:
    def __init__(self, root, known=None):
        self.path = root
        self.root = Node(root, None, None)
        self.state = "looking"  # then "done" or "stopped"
        self.files = self.denied = 0
        self.cleanable = {}     # id -> [entry, size]
        self.biggest = []       # heap of (size, order, folder parts, name)
        self.lock = threading.Condition()
        self._known = known or known_folders()
        self._seen = set()      # on Linux, files with several names
        self._devices = _same_disk(root)
        self._now = time.time()
        # With this prefix Windows accepts paths longer than 260 characters.
        base = "\\\\?\\" + os.path.abspath(root) if WINDOWS else root
        self._pending, self._active = [(base, self.root, ())], 0

    def start(self):
        for _ in range(THREADS):
            threading.Thread(target=self._work, daemon=True).start()
        return self

    def wait(self, seconds=None):
        with self.lock:
            return self.lock.wait_for(lambda: self.state != "looking", seconds)

    def stop(self):
        with self.lock:
            if self.state == "looking":
                self.state = "stopped"
                self._pending.clear()
                self.lock.notify_all()

    # ---------- walking ----------

    def _work(self):
        while True:
            with self.lock:
                while not self._pending and self._active:
                    self.lock.wait()
                if not self._pending:
                    if self.state == "looking":
                        self.state = "done"
                        self.lock.notify_all()
                    return
                path, node, parts = self._pending.pop()
                self._active += 1
            found = None
            try:
                found = self._read(path)
            finally:
                with self.lock:
                    self._active -= 1
                    if found:
                        self._record(path, node, parts, *found)
                    self.lock.notify_all()

    def _read(self, path):
        """What a folder holds: (folders, files, errors). Runs without blocking the other threads."""
        folders, files, errors = [], [], 0
        try:
            with os.scandir(path) as entries:
                for e in entries:
                    try:
                        s = e.stat(follow_symlinks=False)
                        if stat.S_ISLNK(s.st_mode) or getattr(s, "st_reparse_tag", 0) in (SYMLINK, JUNCTION):
                            continue
                        if e.is_dir(follow_symlinks=False):
                            if WINDOWS or s.st_dev in self._devices:
                                folders.append(e.name)
                        elif WINDOWS:
                            if not s.st_file_attributes & IN_THE_CLOUD:
                                files.append((s.st_size, e.name, s.st_mtime, None))
                        elif stat.S_ISREG(s.st_mode):
                            key = (s.st_dev, s.st_ino) if s.st_nlink > 1 else None
                            files.append((s.st_blocks * 512, e.name, s.st_mtime, key))
                    except OSError:
                        errors += 1
        except OSError:
            errors += 1
        return folders, files, errors

    def _record(self, path, node, parts, folders, files, errors):
        self.denied += errors
        total = cleanable = 0
        entry = node.cleanable
        oldest = self._now - entry["days"] * 86400 if entry and "days" in entry else None
        for size, name, modified, key in files:
            if key:
                if key in self._seen:
                    continue
                self._seen.add(key)
            total += size
            if oldest is None or modified < oldest:
                cleanable += size
            self.files += 1
            item = (size, self.files, parts, name)
            if len(self.biggest) < BIGGEST:
                heapq.heappush(self.biggest, item)
            elif size > self.biggest[0][0]:
                heapq.heapreplace(self.biggest, item)
        if entry and cleanable:
            self.cleanable.setdefault(entry["id"], [entry, 0])[1] += cleanable
        node.loose = total
        while node and total:
            node.size += total
            node = node.parent
        if self.state == "looking":
            self._add_folders(path, parts, folders)

    def _add_folders(self, path, parts, folders):
        parent = self.find(parts)
        for name in folders:
            own = parts + (name,)
            child = Node(name, parent, self._known.folder([p.lower() for p in own]))
            parent.children[name] = child
            self._pending.append((os.path.join(path, name), child, own))

    # ---------- asking ----------

    def find(self, parts):
        """The node for a path, or None if that folder hasn't been seen."""
        node = self.root
        for part in parts:
            node = node.children.get(part)
            if node is None:
                return None
        return node

    def full_path(self, parts):
        return os.path.join(self.path, *parts)

    def file_entry(self, name):
        return self._known.file(name)

    def usage(self):
        return shutil.disk_usage(self.path)


def root_of(disk):
    """'C:' -> 'C:\\'"""
    return disk + "\\" if WINDOWS else disk


def _same_disk(root):
    """Numbers of the mounted parts of the same disk, so we don't wander into another one or /proc."""
    if WINDOWS:
        return ()
    own = os.stat(root).st_dev
    parts = [(p.device, _device(p.mountpoint)) for p in psutil.disk_partitions(all=False)]
    names = {name for name, number in parts if number == own}
    return {own} | {number for name, number in parts if name in names}


def _device(path):
    try:
        return os.stat(path).st_dev
    except OSError:
        return None


def open_folder(path):
    """Shows a folder in the file explorer. Returns whether it could."""
    if not os.path.isdir(path):
        return False
    try:
        if WINDOWS:
            os.startfile(path, "explore")
        else:
            subprocess.Popen(["xdg-open", path], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError:
        return False
    return True
