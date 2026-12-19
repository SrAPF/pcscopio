"""Made-up drivers for the screenshots, with the shape of pcscopio.drivers.look()."""


def _d(ident, name, cls, version, date, provider, inf, signed=True):
    return {"id": ident, "name": name, "cls": cls, "version": version, "date": date, "provider": provider,
            "signed": signed, "inf": inf, "module": "", "taint": ""}


def look():
    return {"system": "windows", "kernel": None, "drivers": [
        _d("PCI\\VEN_10DE&DEV_1C8D\\4&2A1B&0&0008", "Microsoft Basic Display Adapter", "DISPLAY", "10.0.22621.1",
           "2006-06-21", "Microsoft", "display.inf"),
        _d("PCI\\VEN_8086&DEV_3E9B\\3&11583659&0&10", "Intel(R) UHD Graphics 630", "DISPLAY", "31.0.101.2125",
           "2023-05-30", "Intel Corporation", "oem41.inf"),
        _d("PCI\\VEN_10EC&DEV_8168\\4&1A2B&0&00E4", "Realtek PCIe GbE Family Controller", "NET", "10.38.1009.2019",
           "2019-10-09", "Realtek", "oem12.inf"),
        _d("PCI\\VEN_8086&DEV_2723\\4&3C1F&0&00E0", "Intel(R) Wi-Fi 6 AX200 160MHz", "NET", "23.20.0.4",
           "2023-10-17", "Intel", "oem58.inf"),
        _d("HDAUDIO\\FUNC_01&VEN_10EC&DEV_0256\\4&9B2&0&0001", "Realtek High Definition Audio", "MEDIA",
           "6.0.9235.1", "2024-03-11", "Realtek Semiconductor Corp.", "oem23.inf"),
        _d("PCI\\VEN_8086&DEV_A352\\3&11583659&0&B8", "Standard SATA AHCI Controller", "HDC", "10.0.22621.1",
           "2006-06-21", "Microsoft", "mshdc.inf"),
        _d("ACPI\\INT33A1\\0", "Intel(R) Power Engine Plug-in", "SYSTEM", "10.1.18793.8276", "2018-07-19",
           "INTEL", "oem7.inf"),
        _d("USB\\VID_046D&PID_C52B&MI_00\\7&2F3C&0&0000", "Logitech USB Input Device", "HIDCLASS", "10.0.22621.1",
           "2006-06-21", "Microsoft", "input.inf"),
        _d("ROOT\\NET\\0000", "PrivateLink Virtual Adapter", "NET", "2.1.0.0", "2017-03-02", "PrivateLink",
           "oem90.inf", False)]}
