"""Why is my internet down? Checks the path in order and says where it breaks.

This is the only part of PCscopio that reaches the internet, and only when asked. It sends none
of your data: it runs the same checks any browser does when opening a page.
"""
import concurrent.futures
import http.client
import os
import re
import secrets
import socket
import struct
import subprocess
import sys
import time

import psutil

WINDOWS = sys.platform == "win32"
SERVERS = ("1.1.1.1", "8.8.8.8")  # Cloudflare and Google
NAMES = ("example.com", "www.wikipedia.org")
TEST_PAGE = ("detectportal.firefox.com", "/success.txt", b"success")


def check():
    """Yields {'step', 'ok', 'detail'} for each step and finally {'verdict'}."""
    results = {}
    for step, function in STEPS.items():
        ok, detail = function()
        results[step] = dict(detail, ok=ok)
        yield {"step": step, "ok": ok, "detail": detail}
    yield {"verdict": verdict(results)}


def verdict(r):
    """Where the problem is. Order matters: the first break that explains the others wins."""
    if r["exit"]["ok"]:
        if not r["dns"]["ok"]:
            return "your_dns" if r["dns"].get("another_answers") else "dns"
        if not r["web"]["ok"]:
            return "portal" if r["web"].get("reason") == "replaced" else "web"
        return "all_ok"
    if r["web"]["ok"]:
        return "all_ok"  # some company networks block direct access, but browsing works
    if not r["computer"]["ok"]:
        return "computer"
    if not r["router"]["ok"]:
        return "router"
    return "provider"


# ---------- 1. your computer ----------

def _computer():
    states, self_assigned = psutil.net_if_stats(), False
    for name, addresses in psutil.net_if_addrs().items():
        if name not in states or not states[name].isup:
            continue
        for a in addresses:
            if a.family != socket.AF_INET or a.address.startswith("127."):
                continue
            if a.address.startswith("169.254."):
                self_assigned = True  # fallback address: the router didn't give it a real one
            elif gateway():
                return True, {}
    return False, {"reason": "no_address" if self_assigned else "disconnected"}


# ---------- 2. the router ----------

def gateway():
    if WINDOWS:
        output = _run(["route", "print", "-4", "0.0.0.0"])
        routes = re.findall(r"^\s*0\.0\.0\.0\s+0\.0\.0\.0\s+(\S+)\s+[\d.]+\s+(\d+)\s*$", output, re.M)
        routes.sort(key=lambda r: int(r[1]))
        return routes[0][0] if routes else None
    try:
        with open("/proc/net/route") as f:
            routes = [line.split() for line in f.readlines()[1:]]
    except OSError:
        return None
    routes = sorted((int(r[6]), r[2]) for r in routes if r[1] == "00000000")
    return socket.inet_ntoa(struct.pack("<I", int(routes[0][1], 16))) if routes else None


def _router():
    ip = gateway()
    if not ip:
        return False, {"reason": "no_router"}
    if not re.fullmatch(r"[\d.]+", ip) or ip == "0.0.0.0":
        return True, {"reason": "vpn"}  # with a VPN there may be no address to ask
    command = ["ping", "-n", "2", "-w", "1000", ip] if WINDOWS else ["ping", "-c", "2", "-W", "1", ip]
    # "TTL=" only shows up if it really answered, and it is spelled the same in every language.
    if re.search(r"ttl=", _run(command), re.I):
        return True, {"ip": ip}
    return None, {"reason": "silent", "ip": ip}  # None: it may not be a failure


def _run(arguments):
    options = {"creationflags": subprocess.CREATE_NO_WINDOW} if WINDOWS else {}
    try:
        r = subprocess.run(arguments, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                           stdin=subprocess.DEVNULL, timeout=8, env=dict(os.environ, LC_ALL="C"), **options)
        return r.stdout.decode("latin-1")
    except (OSError, subprocess.TimeoutExpired):
        return ""


# ---------- 3. the way out to the internet ----------

def _exit():
    for ip in SERVERS:
        start = time.perf_counter()
        try:
            socket.create_connection((ip, 443), timeout=3).close()
            return True, {"ms": round((time.perf_counter() - start) * 1000)}
        except OSError:
            continue
    return False, {}


# ---------- 4. the internet address book (DNS) ----------

def _with_limit(function, seconds):
    """getaddrinfo has no time limit, so we set one from outside."""
    pool = concurrent.futures.ThreadPoolExecutor(1)
    try:
        return pool.submit(function).result(seconds)
    except (OSError, concurrent.futures.TimeoutError):
        return None
    finally:
        pool.shutdown(wait=False)


def _dns():
    for name in NAMES:
        if _with_limit(lambda: socket.getaddrinfo(name, 443), 5):
            return True, {}
    return False, {"another_answers": any(ask_dns(ip, NAMES[0]) for ip in SERVERS)}


def ask_dns(server, name):
    """Asks one particular DNS, bypassing the one set up on the computer."""
    number = secrets.token_bytes(2)
    body = b"".join(bytes([len(p)]) + p.encode() for p in name.split(".")) + b"\0"
    question = number + struct.pack(">5H", 0x0100, 1, 0, 0, 0) + body + struct.pack(">2H", 1, 1)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.settimeout(2)
        try:
            s.connect((server, 53))
            s.send(question)
            r = s.recv(512)
        except OSError:
            return False
    answers = struct.unpack(">H", r[6:8])[0] if len(r) >= 12 else 0
    return r[:2] == number and r[3] & 0x0F == 0 and answers > 0


# ---------- 5. a web page ----------

def _web():
    server, page, expected = TEST_PAGE

    def ask():
        connection = http.client.HTTPConnection(server, timeout=5)
        try:
            connection.request("GET", page, headers={"User-Agent": "Mozilla/5.0", "Cache-Control": "no-cache"})
            r = connection.getresponse()
            return r.status, r.read(200)
        finally:
            connection.close()

    try:
        answer = _with_limit(ask, 12)
    except http.client.HTTPException:
        answer = None
    if answer is None:
        return False, {"reason": "no_answer"}
    status, body = answer
    if status == 200 and body.strip() == expected:
        return True, {}
    # Hotels and airports swap the page for their own until you accept the terms.
    return False, {"reason": "replaced" if status in (200, 301, 302, 303, 307, 308, 511) else "no_answer"}


STEPS = {"computer": _computer, "router": _router, "exit": _exit, "dns": _dns, "web": _web}
