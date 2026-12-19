"""A made-up Linux server for the screenshots, with the shape of pcscopio.server_review.look()."""
from pcscopio.server_review import _check

GB = 2**30


def look():
    return {"system": "linux", "admin": False, "checks": [
        _check("ssh_passwords", "warning", port=22),
        _check("ssh_root", "ok"),
        _check("exposed", "warning", ports=[80, 443, 5432], names={80: "nginx", 443: "nginx", 5432: "postgres"},
               risky=[5432]),
        _check("firewall", "ok", state="on", kind="ufw"),
        _check("updates", "critical", tool="apt", total=23, security=7, days=1),
        _check("automatic", "ok", tool="apt", state="on"),
        _check("reboot", "warning", packages=["linux-image-6.8.0-51-generic"]),
        _check("disk", "ok", name="/", free=31 * GB, total=78 * GB, percent=39.7, files=88.0),
        _check("units", "ok", units=[]),
        _check("guard", "ok", state="on", name="fail2ban"),
        _check("clock", "ok"),
    ]}
