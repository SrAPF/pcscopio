"""A made-up router with a few ports opened by UPnP, with the shape of pcscopio.upnp.look()."""

MAPPINGS = [(3074, "UDP", 3074, "192.168.1.31", "Xbox", 0, False, "Microsoft"),
            (51413, "TCP", 51413, "192.168.1.23", "Transmission at 51413", 3600, True, None),
            (51413, "UDP", 51413, "192.168.1.23", "Transmission at 51413", 3600, True, None),
            (8080, "TCP", 80, "192.168.1.60", "IPCamera", 0, False, "TP-Link Technologies")]


def look():
    return {"system": "windows", "refused": None, "gateway": "192.168.1.1", "wifi": True, "answered": 1,
            "ignored": 0, "problem": None, "status": "Connected", "capped": False, "seconds": 2.8,
            "router": {"ip": "192.168.1.1", "gateway": True, "name": "Home Router", "maker": "TP-Link",
                       "model": "Archer AX55"},
            "public": {"kind": "public", "masked": "81.•.•.•"},
            "mappings": [{"external": ext, "protocol": proto, "internal_port": port, "client": client,
                          "remote": "", "description": name, "lease": lease, "enabled": True, "self": me,
                          "maker": maker, "known": True}
                         for ext, proto, port, client, name, lease, me, maker in MAPPINGS]}
