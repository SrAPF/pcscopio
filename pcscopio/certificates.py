"""Root certificates that are not on the usual lists: added by antivirus, companies, programs or someone else."""
import base64
import ctypes
import functools
import glob
import hashlib
import json
import os
import re
import socket
import sys
import threading
import time

from .console import bold, paragraph
from .texts import DATA, t

WINDOWS = sys.platform == "win32"
if WINDOWS:
    import winreg

CACHE = 300  # seconds: certificates change rarely
# The oldest roots that come with Windows itself and are not in Microsoft's downloadable list.
WINDOWS_OWN = {
    "245c97df7514e7cf2df8be72ae957b9e04741e85": "Copyright (c) 1997 Microsoft Corp.",
    "7f88cd7223f3c813818c994614a89c99fa3b5247": "Microsoft Authenticode(tm) Root Authority",
    "a43489159a520f0d93d032ccaf37e7fe20a8b419": "Microsoft Root Authority",
    "cdd4eeae6000ac7f40c3802c171e30148030c072": "Microsoft Root Certificate Authority",
    "3b1efd3a66ea28b16697394703a72ca340a05bd5": "Microsoft Root Certificate Authority 2010",
    "8f43288ad272f3103b6fb1428485ea3014c0bcfe": "Microsoft Root Certificate Authority 2011",
    "18f7c1fcc3090203fd5baa2f861a754976c8dd25": "NO LIABILITY ACCEPTED, (c)97 VeriSign, Inc.",
    "be36a4562fb2ee05dbb3d32323adf445084ed656": "Thawte Timestamping CA",
}
# What the name of an extra certificate usually means. The first that matches wins.
KINDS = (
    ("dangerous", r"superfish|edellroot|privdog|komodia|sendori"),
    ("antivirus", r"kaspersky|avast|\bavg\b|\beset\b|bitdefender|dr\.?web|norton|mcafee|sophos|adguard|trend ?micro"
                  r"|f-secure|avira|webroot|malwarebytes|emsisoft|g ?data|panda security|bullguard|net-defender"),
    ("retired", r"comodo|sectigo|digicert|globalsign|entrust|verisign|thawte|geotrust|go ?daddy|starfield|usertrust"
                r"|addtrust|baltimore|quovadis|certum|unizeto|identrust|google trust|\bisrg\b|actalis|buypass"
                r"|swisssign|telesec|harica|ssl\.com|microsec|netlock|certigna|firmaprofesional|izenpe|\baccv\b"
                r"|camerfirma|secom|trustwave|affirmtrust|d-trust|emudhra|telia|e-tugra|certainly|\btwca\b"),
    ("company", r"zscaler|netskope|forti(gate|net)|palo ?alto|blue ?coat|umbrella|forcepoint|websense|check ?point"
                r"|barracuda|sonicwall|lightspeed|securly|goguardian|iboss|cloudflare (gateway|for teams)|squid"),
    ("inspector", r"fiddler|portswigger|burp|charles proxy|mitmproxy|http ?toolkit|proxyman|telerik"),
    ("developer", r"mkcert|localhost|asp\.net|iis express|development|minikube|kubernetes|docker|\bdev\b"),
    ("driver", r"libwdi|universaladb|driver|usb\\vid"),
    ("government", r"\bdnie\b|fnmt|polic[ií]a|ministerio|ministry|government|gobierno"),
    ("local", r"\blocal\b|autofirma"),
)
LEVELS = {"dangerous": "critical", "unknown": "warning", "company": "warning", "inspector": "warning",
          "retired": "ok", "antivirus": "ok", "developer": "ok", "driver": "ok", "government": "ok", "local": "ok",
          "this_computer": "warning"}
ANCHORS = ("/usr/local/share/ca-certificates", "/etc/pki/ca-trust/source/anchors",
           "/etc/ca-certificates/trust-source/anchors", "/usr/share/pki/trust/anchors", "/etc/pki/trust/anchors")
BUNDLES = ("/etc/ssl/certs/ca-certificates.crt", "/etc/pki/tls/certs/ca-bundle.crt", "/etc/ssl/ca-bundle.pem",
           "/etc/ssl/cert.pem")

_cache = {"at": -CACHE, "data": None}
_lock = threading.Lock()


@functools.lru_cache(None)
def known():
    """Mozilla's list, bundled with PCscopio: {sha256: name}, and its date."""
    data = json.loads((DATA / "certificates.json").read_text("utf-8"))
    return {r["sha256"]: r["name"] for r in data["roots"]}, data["date"]


def look():
    with _lock:
        if time.monotonic() - _cache["at"] >= CACHE:
            _cache["data"] = _windows() if WINDOWS else _linux()
            _cache["at"] = time.monotonic()
        return json.loads(json.dumps(_cache["data"]))


def _certificate(der, where, path="", has_key=False, listed=False):
    about = read(der)
    return {"sha1": hashlib.sha1(der).hexdigest(), "sha256": hashlib.sha256(der).hexdigest(), "where": where,
            "path": path, "has_key": has_key, "microsoft": listed, **about}


# ---------- reading a certificate (DER) without any library ----------

def _item(data, at):
    """(tag, start of the value, end of the value)"""
    tag, length = data[at], data[at + 1]
    at += 2
    if length & 0x80:
        count = length & 0x7F
        length = int.from_bytes(data[at:at + count], "big")
        at += count
    return tag, at, at + length


def _children(data, start, end):
    found = []
    while start < end:
        tag, inner, after = _item(data, start)
        found.append((tag, inner, after))
        start = after
    return found


NAMES = {b"\x55\x04\x03": "name", b"\x55\x04\x0a": "organisation", b"\x55\x04\x0b": "unit"}
ENCODINGS = {0x1E: "utf-16-be", 0x1C: "utf-32-be"}


def _name(data, start, end):
    found = {}
    for _, set_start, set_end in _children(data, start, end):
        for _, seq_start, seq_end in _children(data, set_start, set_end):
            parts = _children(data, seq_start, seq_end)
            if len(parts) == 2 and parts[0][0] == 6:
                oid = data[parts[0][1]:parts[0][2]]
                text = data[parts[1][1]:parts[1][2]].decode(ENCODINGS.get(parts[1][0], "utf-8"), "replace")
                if oid in NAMES:
                    found.setdefault(NAMES[oid], text)
    return found


def _date(data, tag, start, end):
    text = data[start:end].decode("ascii", "replace")
    if tag == 0x17:  # two-digit years: 50 to 99 are the 1900s
        text = ("19" if text[:2] >= "50" else "20") + text
    return f"{text[:4]}-{text[4:6]}-{text[6:8]}"


def read(der):
    """{name, organisation, issuer, not_before, not_after}; empty texts if the certificate is unusual."""
    about = {"name": "", "organisation": "", "issuer": "", "not_before": "", "not_after": "", "self_signed": False}
    try:
        _, start, end = _item(der, 0)
        _, start, end = _item(der, start)
        parts = _children(der, start, end)
        if parts[0][0] == 0xA0:
            parts = parts[1:]
        issuer, validity, subject = parts[2], parts[3], parts[4]
        name = _name(der, subject[1], subject[2])
        by = _name(der, issuer[1], issuer[2])
        times = _children(der, validity[1], validity[2])
        about.update(name=name.get("name") or name.get("unit") or name.get("organisation", ""),
                     organisation=name.get("organisation", ""),
                     issuer=by.get("name") or by.get("organisation", ""),
                     not_before=_date(der, *times[0]), not_after=_date(der, *times[1]),
                     self_signed=der[issuer[1]:issuer[2]] == der[subject[1]:subject[2]])
    except (IndexError, ValueError):
        pass
    return about


# ---------- Windows ----------

# Where a root can be: the person's own, the computer's, from a rule, or downloaded by Windows as needed.
STORES = (("user", 0x10000, "Root"), ("policy", 0x70000, "Root"), ("machine", 0x20000, "Root"),
          ("policy", 0x80000, "Root"), ("policy", 0x90000, "Root"), ("update", 0x20000, "AuthRoot"))


def _windows():
    from ctypes import wintypes as w

    class Context(ctypes.Structure):
        _fields_ = [("encoding", w.DWORD), ("data", ctypes.POINTER(ctypes.c_ubyte)), ("size", w.DWORD),
                    ("info", ctypes.c_void_p), ("store", ctypes.c_void_p)]

    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    crypt.CertOpenStore.restype = ctypes.c_void_p
    crypt.CertOpenStore.argtypes = [ctypes.c_void_p, w.DWORD, ctypes.c_void_p, w.DWORD, ctypes.c_void_p]
    crypt.CertEnumCertificatesInStore.restype = ctypes.POINTER(Context)
    crypt.CertEnumCertificatesInStore.argtypes = [ctypes.c_void_p, ctypes.POINTER(Context)]
    crypt.CertGetCertificateContextProperty.argtypes = [ctypes.POINTER(Context), w.DWORD, ctypes.c_void_p,
                                                        ctypes.POINTER(w.DWORD)]
    crypt.CertCloseStore.argtypes = [ctypes.c_void_p, w.DWORD]
    listed = _microsoft_list()
    found, seen = [], {}
    # Read-only and only if it exists: never creates or changes a store.
    for where, flag, store in reversed(STORES):
        handle = crypt.CertOpenStore(ctypes.c_void_p(10), 0, None, flag | 0x8000 | 0x4000, ctypes.c_wchar_p(store))
        if not handle:
            continue
        try:
            context = None
            while True:
                context = crypt.CertEnumCertificatesInStore(handle, context)
                if not context:
                    break
                der = bytes(context.contents.data[:context.contents.size])
                size = w.DWORD()
                has_key = bool(crypt.CertGetCertificateContextProperty(context, 2, None, ctypes.byref(size)))
                sha1 = hashlib.sha1(der).hexdigest()
                if sha1 in seen:
                    # The person's store also shows the computer's: the most specific place wins.
                    seen[sha1]["where"] = "policy" if where == "policy" else seen[sha1]["where"]
                    continue
                seen[sha1] = _certificate(der, where, has_key=has_key, listed=sha1 in listed["ids"])
                found.append(seen[sha1])
        finally:
            crypt.CertCloseStore(handle, 0)
    return {"system": "windows", "computer": socket.gethostname(), "certificates": found,
            "microsoft": len(listed["ids"]), "microsoft_date": listed["date"], "bundle": ""}


def _microsoft_list():
    """The roots of Microsoft's programme, from the copy Windows keeps: {ids: SHA-1 set, date}."""
    from ctypes import wintypes as w
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            "SOFTWARE\\Microsoft\\SystemCertificates\\AuthRoot\\AutoUpdate") as key:
            encoded = winreg.QueryValueEx(key, "EncodedCtl")[0]
    except OSError:
        return {"ids": set(), "date": ""}

    class Blob(ctypes.Structure):
        _fields_ = [("size", w.DWORD), ("data", ctypes.POINTER(ctypes.c_ubyte))]

    class Entry(ctypes.Structure):
        _fields_ = [("subject", Blob), ("attributes", w.DWORD), ("attribute", ctypes.c_void_p)]

    class Usage(ctypes.Structure):
        _fields_ = [("count", w.DWORD), ("names", ctypes.c_void_p)]

    class Info(ctypes.Structure):
        _fields_ = [("version", w.DWORD), ("usage", Usage), ("list", Blob),
                    ("sequence", Blob), ("this", w.FILETIME), ("next", w.FILETIME), ("algorithm", ctypes.c_char_p),
                    ("parameters", Blob), ("count", w.DWORD), ("entries", ctypes.POINTER(Entry))]

    class List(ctypes.Structure):
        _fields_ = [("encoding", w.DWORD), ("data", ctypes.c_void_p), ("size", w.DWORD),
                    ("info", ctypes.POINTER(Info))]

    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    crypt.CertCreateCTLContext.restype = ctypes.POINTER(List)
    crypt.CertCreateCTLContext.argtypes = [w.DWORD, ctypes.c_char_p, w.DWORD]
    crypt.CertFreeCTLContext.argtypes = [ctypes.POINTER(List)]
    context = crypt.CertCreateCTLContext(0x10001, encoded, len(encoded))
    if not context:
        return {"ids": set(), "date": ""}
    try:
        info = context.contents.info.contents
        ids = {bytes(info.entries[i].subject.data[:info.entries[i].subject.size]).hex() for i in range(info.count)}
        stamp = (info.this.dwHighDateTime << 32 | info.this.dwLowDateTime) / 10**7 - 11644473600
        date = time.strftime("%Y-%m-%d", time.gmtime(stamp)) if stamp > 0 else ""
    finally:
        crypt.CertFreeCTLContext(context)
    return {"ids": ids, "date": date}


# ---------- Linux ----------

PEM = re.compile(rb"-----BEGIN CERTIFICATE-----(.+?)-----END CERTIFICATE-----", re.S)


def _pem(path):
    try:
        if os.path.getsize(path) > 10 * 2**20:
            return []
        with open(path, "rb") as file:
            text = file.read()
    except OSError:
        return []
    found = []
    for body in PEM.findall(text):
        try:
            found.append(base64.b64decode(b"".join(body.split())))
        except ValueError:
            continue
    if not found and text[:1] == b"\x30":  # some tools leave a single certificate in binary form
        found.append(text)
    return found


def _linux(anchors=ANCHORS, bundles=BUNDLES):
    found, seen = [], set()
    for folder in anchors:
        for path in sorted(glob.glob(folder + "/**/*", recursive=True)):
            if os.path.isfile(path):
                for der in _pem(path):
                    sha1 = hashlib.sha1(der).hexdigest()
                    if sha1 not in seen:
                        seen.add(sha1)
                        found.append(_certificate(der, "added", path=path))
    bundle = next((b for b in bundles if os.path.isfile(b)), "")
    for der in _pem(bundle) if bundle else []:
        sha1 = hashlib.sha1(der).hexdigest()
        if sha1 not in seen:
            seen.add(sha1)
            found.append(_certificate(der, "bundle", path=bundle))
    return {"system": "linux", "computer": socket.gethostname(), "certificates": found, "microsoft": 0,
            "microsoft_date": "", "bundle": bundle}


# ---------- in words ----------

def kind(c, computer):
    words = f"{c['name']} {c['organisation']} {c['issuer']}".lower()
    if computer and c["name"].lower() == computer.lower():
        return "this_computer"
    for k, pattern in KINDS:
        if re.search(pattern, words):
            return k
    return "unknown"


def tell(data, lang):
    mozilla, date = known()
    usual, extra, older = 0, [], 0
    for c in data["certificates"]:
        if c["microsoft"] or c["sha256"] in mozilla or c["sha1"] in WINDOWS_OWN:
            usual += 1
            continue
        if c["where"] == "bundle":
            older += 1  # Linux distributions keep roots that Mozilla dropped a while longer
            continue
        extra.append(_tell_extra(c, data, lang))
    order = ("critical", "warning", "ok")
    extra.sort(key=lambda e: (order.index(e["level"]), e["name"].lower()))
    worrying = sum(e["level"] != "ok" for e in extra)
    if not data["certificates"]:
        headline = t(lang, "certificates.headline.nothing")
    elif not extra:
        headline = t(lang, "certificates.headline.none")
    elif worrying:
        headline = t(lang, "certificates.headline.worrying." + ("one" if worrying == 1 else "many"), n=worrying)
    else:
        headline = t(lang, "certificates.headline.explained." + ("one" if len(extra) == 1 else "many"), n=len(extra))
    lists = t(lang, "certificates.lists.windows", microsoft=data["microsoft"], date=data["microsoft_date"] or "?",
              mozilla=len(mozilla), mozilla_date=date) if data["system"] == "windows" else t(
        lang, "certificates.lists.linux", mozilla=len(mozilla), mozilla_date=date, bundle=data["bundle"] or "?")
    notes = [t(lang, "certificates.note.what"), lists]
    if older:
        notes.insert(0, t(lang, "certificates.older", n=older))
    if data["system"] == "windows":
        notes.append(t(lang, "certificates.note.firefox"))
    return {"headline": headline, "summary": t(lang, "certificates.usual", n=usual, total=len(data["certificates"])),
            "certificates": extra, "notes": notes, "source": t(lang, "certificates.source")}


def _tell_extra(c, data, lang):
    k = kind(c, data["computer"])
    name = c["name"] or c["organisation"] or c["sha1"][:16]
    lines = [t(lang, "certificates.kind." + k, name=name)]
    if c["has_key"]:
        lines.append(t(lang, "certificates.has_key"))
    if c["not_after"] and c["not_after"] < time.strftime("%Y-%m-%d"):
        lines.append(t(lang, "certificates.expired", date=c["not_after"]))
    facts = []
    if c["organisation"] and c["organisation"] != name:
        facts.append([t(lang, "certificates.fact.organisation"), c["organisation"]])
    if c["issuer"] and not c["self_signed"]:
        facts.append([t(lang, "certificates.fact.issuer"), c["issuer"]])
    if c["not_before"]:
        facts.append([t(lang, "certificates.fact.made"), c["not_before"]])
    if c["not_after"]:
        facts.append([t(lang, "certificates.fact.until"), c["not_after"]])
    facts.append([t(lang, "certificates.fact.where"), t(lang, "certificates.where." + c["where"])])
    if c["path"]:
        facts.append([t(lang, "certificates.fact.file"), c["path"]])
    facts.append(["SHA-1", c["sha1"]])
    how_key = "antivirus" if k == "antivirus" else c["where"]
    level = LEVELS[k]
    if k == "unknown" and c["has_key"]:
        level = "critical"
    return {"id": c["sha1"], "name": name, "kind": k, "level": level, "kind_text": t(lang, "certificates.label." + k),
            "lines": lines, "facts": facts,
            "how": t(lang, "certificates.how." + how_key, name=name, path=c["path"] or "?")}


# ---------- console ----------

def show(told, lang, everything):
    print(bold(told["headline"]))
    paragraph(told["summary"])
    for c in told["certificates"]:
        print()
        print(("!! " if c["level"] == "critical" else "!  " if c["level"] == "warning" else "   ") + bold(c["name"])
              + f"  ({c['kind_text']})")
        for line in c["lines"]:
            paragraph(line, 4)
        if everything:
            for label, value in c["facts"]:
                print(f"    {label}: {value}")
            paragraph("> " + c["how"], 4)
    print()
    for note in told["notes"]:
        paragraph(note)
