"""Builds pcscopio/data/devices/makers.gz, the makers of network cards, from Wireshark's "manuf" list.

    curl -o manuf https://www.wireshark.org/download/automated/data/manuf
    python tools/build_devices.py manuf

Wireshark's list is GPL 2.0 or later (compatible with PCscopio's GPL 3) and comes from the IEEE public registry.
The names are shortened here: "Samsung Electronics Co.,Ltd" becomes "Samsung Electronics".
"""
import gzip
import pathlib
import re
import sys

OUT = pathlib.Path(__file__).resolve().parent.parent / "pcscopio" / "data" / "devices" / "makers.gz"
ENDINGS = {"co", "co.", "corp", "corp.", "corporation", "inc", "inc.", "incorporated", "ltd", "ltd.", "limited",
           "llc", "l.l.c.", "gmbh", "ag", "sa", "s.a.", "s.a", "b.v.", "bv", "pte", "pte.", "srl", "s.r.l.", "oy", "ab",
           "a/s", "as", "asa", "kg", "k.k.", "plc", "pty", "pty.", "company", "co.ltd", "co.,ltd", "co.,ltd.", "sdn",
           "bhd", "bhd.", "s.p.a.", "spa", "kft", "kft.", "s.l.", "sl", "sas", "s.a.s.", "nv", "n.v.",
           "e.v.", "ug", "&"}


def clean(name):
    name = re.sub(r"\([^)]*\)", " ", name).split(",")[0]
    words = name.split()
    while len(words) > 1 and words[-1].lower().strip() in ENDINGS:
        words.pop()
    # Long words in capitals read as shouting: "HUAWEI TECHNOLOGIES" -> "Huawei Technologies"
    words = ["-".join(p.capitalize() if p.isupper() and len(p) > 4 else p for p in w.split("-")) for w in words]
    return " ".join(words).strip(" .")


def main(source):
    lines = []
    for line in pathlib.Path(source).read_text("utf-8").splitlines():
        parts = line.split("\t")
        if line.startswith("#") or len(parts) < 3:
            continue
        block, name = parts[0].strip(), clean(parts[2].strip())
        prefix, _, bits = block.partition("/")
        digits = prefix.replace(":", "").replace("-", "").upper()
        digits = digits[:int(bits) // 4] if bits else digits[:6]
        if name and len(digits) in (6, 7, 9):
            lines.append(f"{digits}\t{name}")
    head = ["# Makers of network cards by the start of their address. From Wireshark's manuf list",
            "# (https://www.wireshark.org/download/automated/data/manuf), GPL 2.0 or later, which comes from the",
            "# IEEE public registry. Names shortened by tools/build_devices.py."]
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_bytes(gzip.compress("\n".join(head + lines).encode("utf-8") + b"\n", 9, mtime=0))
    print(len(lines), "makers,", OUT.stat().st_size // 1024, "KB")


if __name__ == "__main__":
    main(sys.argv[1])
