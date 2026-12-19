"""Made-up USB devices for the screenshots, with the shape of pcscopio.usb.look()."""
import time

from pcscopio.usb import _thing

DAY = 86400


def look():
    now = time.time()
    return {"system": "windows", "history": True, "more": 0,
            "drives": [{"name": "E:", "label": "HOLIDAYS", "size": 64 * 2**30}],
            "now": [_thing(id="usb-1", name="SanDisk Ultra Fit", maker="SanDisk", kinds=["storage"], present=True,
                           labels=["HOLIDAYS"], first=now - 200 * DAY, arrival=now - 3600, removal=now - 2 * DAY),
                    _thing(id="usb-2", name="Galaxy A54", maker="Samsung Electronics", kinds=["phone"], present=True,
                           files=False, first=now - 90 * DAY, arrival=now - 600),
                    _thing(id="usb-3", name="USB Receiver", maker="Logitech", kinds=["keyboard_mouse"], present=True,
                           first=now - 400 * DAY, arrival=now - 5 * 3600)],
            "inside": [_thing(id="usb-4", name="Integrated Webcam", maker="Chicony Electronics", kinds=["camera"],
                              present=True, inside=True),
                       _thing(id="usb-5", name="Intel Wireless Bluetooth", maker="Intel", kinds=["bluetooth"],
                              present=True, inside=True)],
            "before": [_thing(id="usb-6", name="Kingston DataTraveler 3.0", maker="Kingston Technology",
                              kinds=["storage"], labels=["WORK"], first=now - 300 * DAY, arrival=now - 12 * DAY,
                              removal=now - 12 * DAY + 1800),
                       _thing(id="usb-7", name="Xbox Wireless Controller", maker="Microsoft", kinds=["gamepad"],
                              first=now - 150 * DAY, arrival=now - 20 * DAY, removal=now - 20 * DAY + 7200),
                       _thing(id="usb-8", name="Canon EOS 250D", maker="Canon", kinds=["camera"],
                              first=now - 100 * DAY, arrival=now - 45 * DAY, removal=now - 45 * DAY + 900)]}
