"""Builds pcscopio/data/usb.json, the makers of USB devices (vendors only), from usb.ids.

    curl -o usb.ids http://www.linux-usb.org/usb.ids
    python tools/build_usb.py usb.ids

usb.ids is GPL 2.0 or later, or BSD 3-Clause, either of which can go with PCscopio's GPL 3.
Endings such as "Inc." are removed, and a few common phone makers missing from the list are added.
"""
import json
import pathlib
import re
import sys

OUT = pathlib.Path(__file__).resolve().parent.parent / "pcscopio" / "data" / "usb.json"
SUFFIX = re.compile(r"[,.]?\s+(inc|corp|corporation|co|ltd|limited|llc|gmbh|ag|s\.?a|b\.?v|oy|ab|plc|pte|kg|srl|s\.?p\.?a"
                    r"|k\.?k)\.?$", re.I)
EXTRA = {"22d9": "OPPO", "2a70": "OnePlus", "2d95": "vivo"}  # phones sold widely, not in usb.ids yet


def main(source):
    vendors, version = {}, ""
    for line in open(source, encoding="utf-8", errors="replace"):
        if line.startswith("# Version:"):
            version = line.split(":", 1)[1].strip()
        m = re.match(r"^([0-9a-f]{4})  (.+)$", line.rstrip("\n"))
        if m:
            name = m.group(2).strip()
            for _ in range(3):
                name = SUFFIX.sub("", name).strip().rstrip(",")
            vendors[m.group(1)] = name
    vendors.update({k: v for k, v in EXTRA.items() if k not in vendors})
    data = {"source": f"usb.ids from linux-usb.org, version {version}, vendors only, plus vivo, OPPO and OnePlus phones "
                      "added by hand", "licence": "GPL-2.0-or-later or BSD-3-Clause", "vendors": vendors}
    OUT.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), "utf-8")
    print(len(vendors), version)


if __name__ == "__main__":
    main(sys.argv[1])
