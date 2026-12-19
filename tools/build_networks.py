"""Builds pcscopio/data/networks.bin.gz: who owns each IP address and which country it is in.

Sources, both public domain (PDDL 1.0):
  - iptoasn.com                      -> company that owns the network
  - sapics/ip-location-db            -> country of the server (server-country)

Usage:  python tools/build_networks.py [folder with the files already downloaded]
"""
import array
import bisect
import csv
import gzip
import io
import ipaddress
import json
import pathlib
import re
import struct
import sys
import time
import urllib.request

COMPANIES = ("ip2asn-combined.tsv.gz", "https://iptoasn.com/data/ip2asn-combined.tsv.gz")
COUNTRIES = ("server-country.csv",
             "https://github.com/sapics/ip-location-db/releases/download/latest/server-country.csv")
TARGET = pathlib.Path(__file__).parent.parent / "pcscopio" / "data" / "networks.bin.gz"


def read(name, url):
    if len(sys.argv) > 1:
        return (pathlib.Path(sys.argv[1]) / name).read_bytes()
    request = urllib.request.Request(url, headers={"User-Agent": "pcscopio-build"})
    with urllib.request.urlopen(request, timeout=120) as r:
        return r.read()


def clean(name):
    """'CLOUDFLARENET - Cloudflare, Inc.' and 'CLOUD-NET Cloudflare, Inc.' -> 'Cloudflare, Inc.'"""
    if " - " in name:
        name = name.split(" - ", 1)[1]
    return re.sub(r"^[A-Z0-9]+([-_][A-Z0-9]+)+ +(?=\S)", "", name.strip())


def position(text):
    """(version, number). The first half of an IPv6 address is enough: networks are never smaller."""
    ip = ipaddress.ip_address(text)
    return (4, int(ip)) if ip.version == 4 else (6, int(ip) >> 64)


def ranges(rows):
    """Turns (start, end, value) rows into sorted lists, with gaps set to None."""
    result = {4: ([], []), 6: ([], [])}
    following = {4: 0, 6: 0}
    for start, end, value in rows:
        v, a = position(start)
        _, b = position(end)
        starts, values = result[v]
        if a < following[v]:
            continue
        if a > following[v]:
            starts.append(following[v])
            values.append(None)
        starts.append(a)
        values.append(value)
        following[v] = b + 1
    for v, top in ((4, 2**32), (6, 2**64)):
        if following[v] < top:
            result[v][0].append(following[v])
            result[v][1].append(None)
    return result


def main():
    lines = io.StringIO(gzip.decompress(read(*COMPANIES)).decode("utf-8", "replace"))
    fields = (line.rstrip("\n").split("\t") for line in lines)
    companies = ranges((f[0], f[1], clean(f[4]) if f[2] != "0" else None) for f in fields if len(f) >= 5)
    countries = ranges(f for f in csv.reader(io.StringIO(read(*COUNTRIES).decode())) if len(f) == 3)

    table, index = [["", ""]], {(None, None): 0}
    blocks = []
    for v, kind in ((4, "I"), (6, "Q")):
        (starts_a, values_a), (starts_b, values_b) = companies[v], countries[v]
        starts, values = array.array(kind), array.array("I")
        for cut in sorted(set(starts_a) | set(starts_b)):
            pair = (values_a[bisect.bisect_right(starts_a, cut) - 1],
                    values_b[bisect.bisect_right(starts_b, cut) - 1])
            if pair not in index:
                index[pair] = len(table)
                table.append([pair[0] or "", pair[1] or ""])
            if values and values[-1] == index[pair]:
                continue
            starts.append(cut)
            values.append(index[pair])
        blocks += [starts, values]
        print(f"IPv{v}: {len(starts)} ranges")
    if sys.byteorder == "big":
        for block in blocks:
            block.byteswap()
    header = json.dumps({"date": time.strftime("%Y-%m-%d"), "ranges": [len(blocks[0]), len(blocks[2])],
                         "table": table}, ensure_ascii=False, separators=(",", ":")).encode()
    body = struct.pack("<I", len(header)) + header + b"".join(b.tobytes() for b in blocks)
    TARGET.write_bytes(gzip.compress(body, 9, mtime=0))
    print(f"{TARGET.name}: {TARGET.stat().st_size / 1e6:.1f} MB, {len(table)} company-country pairs")


if __name__ == "__main__":
    main()
