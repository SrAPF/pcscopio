"""A made-up laptop for the screenshots, with the shape of pcscopio.machine.look(). Its disks match sample/health.py."""
import datetime

GB = 2**30


def look():
    return {
        "system": "windows",
        "processor": {"name": "Intel(R) Core(TM) i5-7300HQ CPU @ 2.50GHz", "cores": 4, "threads": 4, "mhz": 2496,
                      "bits64": True},
        "memory": {"total": 16 * GB, "usable": 16 * GB - 310 * 2**20, "used_percent": 62, "slots": 2, "max": 32 * GB,
                   "low_memory_events": 0,
                   "modules": [{"size": 8 * GB, "type": "DDR4", "speed": 2400, "form": "sodimm"},
                               {"size": 8 * GB, "type": "DDR4", "speed": 2400, "form": "sodimm"}]},
        "graphics": [{"name": "Intel(R) HD Graphics 630", "memory": 128 * 2**20},
                     {"name": "NVIDIA GeForce GTX 1050", "memory": 4 * GB}],
        "screens": [{"name": None, "width": 1920, "height": 1080, "hz": 60, "inches": 15.5}],
        "disks": [{"model": "Samsung SSD 980 500GB", "kind": "nvme", "size": 512110190592, "usb": False, "system": True},
                  {"model": "ST1000LM035-1RK172", "kind": "hdd", "size": 1000204886016, "usb": False, "system": False}],
        "os": {"family": 10, "version": "22H2", "build": 19045, "update": 6456, "edition": "Professional",
               "installed": 1546300800},
        "model": {"maker": "Acme", "product": "TravelBook 15", "firmware_date": "2019-03-12", "chassis": 10},
        "windows11": {"tpm": 2, "uefi": True, "secure_boot": True},
        "system_disk_free": 41 * GB,
        "today": datetime.date.today().isoformat(),
    }
