"""Made-up root certificates, with the shape of pcscopio.certificates.look()."""
import json

from pcscopio.texts import DATA


def _cert(sha1, name, where, organisation="", issuer="", made="2025-01-01", until="2035-01-01", has_key=False,
          microsoft=False, sha256=None, self_signed=True):
    return {"sha1": sha1, "sha256": sha256 or "0" * 64, "where": where, "path": "", "has_key": has_key,
            "microsoft": microsoft, "name": name, "organisation": organisation, "issuer": issuer or name,
            "not_before": made, "not_after": until, "self_signed": self_signed}


def look():
    usual = json.loads((DATA / "certificates.json").read_text("utf-8"))["roots"][:58]
    certificates = [_cert(r["sha1"], r["name"], "machine", microsoft=True, sha256=r["sha256"]) for r in usual]
    certificates += [
        _cert("a1b2c3d4e5f60718293a4b5c6d7e8f9012345678", "Avast Web/Mail Shield Root", "machine",
              organisation="Avast Web/Mail Shield", made="2026-03-02", until="2036-02-28", has_key=True),
        _cert("0f1e2d3c4b5a69788796a5b4c3d2e1f001234567", "mkcert alex@DESKTOP-ALEX", "user",
              organisation="mkcert development CA", made="2026-06-11", until="2036-06-11", has_key=True),
        _cert("9988776655443322110099887766554433221100", "Secure Browsing Root CA", "machine",
              organisation="Net Helper Ltd", made="2026-11-20", until="2046-11-20", has_key=True),
    ]
    return {"system": "windows", "computer": "desktop-alex", "certificates": certificates, "microsoft": 545,
            "microsoft_date": "2026-11-07", "bundle": ""}
