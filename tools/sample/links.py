"""A made-up computer with a slow cable and a USB 3 disk in a USB 2 socket, with the shape of pcscopio.links.look()."""


def look():
    return {"system": "windows", "usb_read": True, "disks": [], "disks_read": False,
            "network": [{"name": "Intel(R) Ethernet Connection I219-V", "kind": "ethernet", "connected": True,
                         "speed": 100, "most": 1000, "full_duplex": True, "partner": None, "band": None, "rate": None,
                         "five": False},
                        {"name": "Intel(R) Wi-Fi 6 AX201 160MHz", "kind": "wifi", "connected": True, "speed": 433,
                         "most": None, "full_duplex": False, "partner": None, "band": "5", "rate": 866,
                         "five": False}],
            "usb": [{"name": "Expansion Desk", "speed": "high", "capable": "super", "inside": False},
                    {"name": "USB Receiver", "speed": "full", "capable": "high_or_less", "inside": False},
                    {"name": "Integrated Webcam", "speed": "high", "capable": "high_or_less", "inside": True}]}
