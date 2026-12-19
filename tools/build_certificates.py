"""Builds pcscopio/data/certificates.json, Mozilla's trusted roots (names and fingerprints only), from curl's copy.

    curl -o cacert.pem https://curl.se/ca/cacert.pem
    python tools/build_certificates.py cacert.pem pcscopio/data/certificates.json

Mozilla's list is MPL 2.0, which can go with PCscopio's GPL 3.
"""
import base64, datetime, hashlib, json, re, sys
text = open(sys.argv[1], encoding="utf-8").read()
date = datetime.datetime.strptime(" ".join(re.search(r"Certificate data from Mozilla as of: (.+)", text).group(1).split()), "%a %b %d %H:%M:%S %Y %Z").date().isoformat()
roots = []
for name, body in re.findall(r"\n\n([^\n]+)\n=+\n(?:#[^\n]*\n)*-----BEGIN CERTIFICATE-----\n(.+?)-----END CERTIFICATE-----", text, re.S):
    der = base64.b64decode("".join(body.split()))
    roots.append({"name": name.strip(), "sha1": hashlib.sha1(der).hexdigest(), "sha256": hashlib.sha256(der).hexdigest()})
data = {"source": "Mozilla's list of trusted root certificates, as published by curl at https://curl.se/ca/cacert.pem",
        "date": date, "licence": "Mozilla Public License 2.0 (https://mozilla.org/MPL/2.0/)", "roots": roots}
open(sys.argv[2], "w", encoding="utf-8", newline="\n").write(json.dumps({k: v for k, v in data.items() if k != "roots"}, indent=1, ensure_ascii=False)[:-2] + ',\n "roots": [\n' + ",\n".join("  " + json.dumps(r, ensure_ascii=False) for r in roots) + "\n ]\n}\n")
print(len(roots), date)
