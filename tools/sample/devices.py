"""A made-up home network, with the shape of pcscopio.devices.look()."""

DEVICES = [("192.168.1.1", "A4:2B:B0:11:22:30", None, "TP-Link Technologies", False, True),
           ("192.168.1.20", "3C:2A:F4:51:0E:9B", "BRN3C2AF4510E9B", "Brother Industries", False, False),
           ("192.168.1.23", "D8:80:83:12:34:56", "ALEX-LAPTOP", "Cloud Network Technology Singapore", True, False),
           ("192.168.1.31", "F0:D5:BF:6A:00:12", None, "Intel Corporate", False, False),
           ("192.168.1.35", "7A:1C:5E:90:42:AB", "iPhone-de-alex", None, False, False),
           ("192.168.1.40", "B8:27:EB:4C:11:02", "raspberrypi", "Raspberry Pi Foundation", False, False),
           ("192.168.1.52", "5E:01:9D:33:7C:20", None, None, False, False),
           ("192.168.1.60", "50:C7:BF:2D:88:11", None, "TP-Link Technologies", False, False)]


def look():
    return {"system": "windows", "refused": None, "range": "192.168.1.0/24", "seconds": 5.2,
            "network": {"name": "Wi-Fi", "ip": "192.168.1.23", "prefix": 24, "mac": "D8:80:83:12:34:56",
                        "gateway": "192.168.1.1", "wifi": True, "guid": "{00000000-0000-0000-0000-000000000000}"},
            "devices": [{"ip": ip, "mac": mac, "name": name, "maker": maker, "random": int(mac[1], 16) & 2 == 2,
                         "self": me, "router": router} for ip, mac, name, maker, me, router in DEVICES]}
