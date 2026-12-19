"""Made-up Bluetooth devices for the screenshots, with the shape of pcscopio.bluetooth.look()."""
import time

from pcscopio.bluetooth import _device

DAY = 86400


def look():
    now = time.time()
    return {"system": "windows", "radio": "on", "adapter": "Intel Wireless Bluetooth", "read": True, "devices": [
        _device(id="a1b2c3d4e5f6", name="WH-1000XM4", kind="headphones", connected=True, last=now,
                paired=now - 500 * DAY, battery=64),
        _device(id="0c1d2e3f4a5b", name="MX Master 3", kind="mouse", connected=False, last=now - 2 * DAY,
                paired=now - 300 * DAY),
        _device(id="5a6b7c8d9e0f", name="JBL Flip 5", kind="speaker", connected=False, last=now - 210 * DAY,
                paired=now - 700 * DAY),
        _device(id="112233445566", name="Galaxy Watch4", kind="watch", connected=False, last=now - 400 * DAY,
                paired=now - 600 * DAY)]}
