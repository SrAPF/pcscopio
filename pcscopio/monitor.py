"""Looks at the computer: programs, connections and general status. It only reads, never changes anything."""
import os
import sys
import threading
import time

import psutil

from . import windows
from .catalog import catalog, misplaced
from .networks import place

WINDOWS = sys.platform == "win32"
LINUX = sys.platform.startswith("linux")


def own_memory(name, m):
    """Memory of a process without the part it shares with others, so they can be added up."""
    if WINDOWS:
        # Memory compression is the exception: its memory is not reported as private.
        return m.rss if name in ("MemCompression", "Memory Compression") else min(m.rss, m.private)
    return max(m.rss - getattr(m, "shared", 0), 0)


class Monitor:
    """Remembers processes between looks, because measuring CPU means comparing two moments."""

    def __init__(self):
        self._lock = threading.Lock()
        self._known = {}
        self._snapshot = None
        self._taken = 0.0
        self._services = {}
        self._services_taken = None

    # ---------- programs ----------

    def programs(self):
        with self._lock:
            if self._snapshot is None:
                self._read_processes()  # the first time there is nothing to compare with
                time.sleep(0.6)
            if self._snapshot is None or time.monotonic() - self._taken > 1:
                self._snapshot = self._group(self._read_processes())
                self._taken = time.monotonic()
            return self._snapshot

    def _read_processes(self):
        seen, rows, own = {}, [], windows.private_memory()
        cores = psutil.cpu_count() or 1
        for p in psutil.process_iter():
            if p.pid == 0:
                continue  # on Windows this is idle processor time, not a program
            fixed = self._known.get(p.pid)
            try:
                if fixed is None or fixed["process"] != p:
                    fixed = {"process": p, "pid": p.pid, "name": p.name() or "?", "parent": p.ppid(),
                             "path": self._path(p), "started": p.create_time()}
                with p.oneshot():
                    row = dict(fixed, cpu=p.cpu_percent(None) / cores,
                               memory=own.get(p.pid, own_memory(fixed["name"], p.memory_info())))
            except (psutil.Error, OSError):
                continue  # it closed while we were looking
            seen[p.pid] = fixed
            rows.append(row)
        self._known = seen
        return rows

    @staticmethod
    def _path(p):
        try:
            path = p.exe() or ""
            return path if os.path.isabs(path) else ""  # some Windows processes are not a file
        except (psutil.Error, OSError):
            return ""

    @staticmethod
    def _owner(row):
        """Which program a process belongs to: (key, catalogue entry or None)."""
        if LINUX and (row["pid"] == 2 or row["parent"] == 2):
            entry = catalog().entries["linux-kernel"]
        else:
            entry = catalog().find(row["name"])
        return (entry["id"] if entry else "?" + row["name"].lower()), entry

    def _group(self, rows):
        if self._services_taken is None or time.monotonic() - self._services_taken > 30:
            self._services = windows.services()
            self._services_taken = time.monotonic()
        groups, by_pid = {}, {}
        for row in rows:
            key, entry = self._owner(row)
            by_pid[row["pid"]] = key
            g = groups.setdefault(key, {
                "id": key, "entry": entry, "executables": set(), "paths": set(), "pids": [], "parents": set(),
                "cpu": 0.0, "memory": 0, "started": row["started"], "services": set()})
            g["executables"].add(row["name"])
            if row["path"]:
                g["paths"].add(row["path"])
            g["pids"].append(row["pid"])
            g["cpu"] += row["cpu"]
            g["memory"] += row["memory"]
            g["started"] = min(g["started"], row["started"])
            g["services"].update(self._services.get(row["pid"], ()))
        started = {r["pid"]: r["started"] for r in rows}
        for row in rows:
            key, parent = by_pid[row["pid"]], row["parent"]
            # Windows reuses process numbers: a "parent" younger than its child is not its parent.
            if parent in by_pid and by_pid[parent] != key and started[parent] <= row["started"]:
                groups[key]["parents"].add(by_pid[parent])
        for g in groups.values():
            for field in ("executables", "paths", "parents", "services"):
                g[field] = sorted(g[field])
            g["description"], g["company"] = windows.exe_details(g["paths"][0]) if g["paths"] else ("", "")
            g["misplaced"] = misplaced(g["entry"], g["paths"])
        return {"groups": groups, "by_pid": by_pid}

    # ---------- connections ----------

    def connections(self):
        """Who each program is talking to right now."""
        snapshot = self.programs()
        found, ownerless = {}, 0
        for c in psutil.net_connections("inet"):
            if not c.raddr or c.status not in (psutil.CONN_ESTABLISHED, psutil.CONN_SYN_SENT, psutil.CONN_NONE):
                continue
            kind, company, country = place(c.raddr.ip)
            if kind == "self":
                continue
            key = snapshot["by_pid"].get(c.pid)
            if key is None:
                ownerless += 1
                continue
            d = found.setdefault(key, {}).setdefault((kind, company, country), {
                "kind": kind, "company": company, "country": country, "count": 0, "ips": set(), "ports": set()})
            d["count"] += 1
            d["ips"].add(c.raddr.ip)
            d["ports"].add(c.raddr.port)
        programs = []
        for key, destinations in found.items():
            ordered = sorted(destinations.values(), key=lambda d: (d["kind"] != "internet", -d["count"], d["company"]))
            for d in ordered:
                d["ips"], d["ports"] = sorted(d["ips"]), sorted(d["ports"])
            programs.append({"group": snapshot["groups"][key], "destinations": ordered})
        programs.sort(key=lambda p: -sum(d["count"] for d in p["destinations"]))
        return {"programs": programs, "ownerless": ownerless}

    # ---------- general status ----------

    def status(self):
        groups = self.programs()["groups"]
        memory = psutil.virtual_memory()
        battery = psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None
        return {
            "memory": {"total": memory.total, "used": memory.total - memory.available, "percent": memory.percent},
            "cpu": min(sum(g["cpu"] for g in groups.values()), 100.0),
            "disks": disks(),
            "uptime": time.time() - psutil.boot_time(),
            "battery": {"percent": battery.percent, "plugged": battery.power_plugged} if battery else None,
            "groups": groups,
        }


def disks():
    result, seen = [], set()
    for d in psutil.disk_partitions(all=False):
        if "cdrom" in d.opts or d.fstype in ("", "squashfs", "iso9660", "udf") or d.device in seen:
            continue
        # WSL and containers mount single files; those are not disks.
        if not WINDOWS and not os.path.isdir(d.mountpoint):
            continue
        try:
            usage = psutil.disk_usage(d.mountpoint)
        except OSError:
            continue
        if usage.total < 2**30:
            continue  # boot partitions and the like
        seen.add(d.device)
        result.append({"name": d.mountpoint.rstrip("\\") or "/", "total": usage.total, "free": usage.free})
    return result
