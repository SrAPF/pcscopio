"""A made-up Wi-Fi in a block of flats, with the shape of pcscopio.wifi.look()."""
from pcscopio.wifi import _place, network

NEIGHBOURS = [("MOVISTAR_7A21", -61, 2437), ("Vodafone-C4F2", -66, 2437), ("DIGIFIBRA-PLUS-88", -70, 2442),
              ("Lowi9F3A", -74, 2437), ("MiFibra-2B11", -79, 2432), ("Casa Lopez", -82, 2412),
              ("HP-Print-3D-LaserJet", -84, 2437), ("MOVISTAR_7A21_5G", -71, 5180), ("Vodafone-C4F2-5G", -80, 5500)]


def look():
    home = network(ssid="alex-home", bssid="A4:2B:B0:11:22:33", signal=-64, frequency=2437, mine=True, generation="4")
    home5 = network(ssid="alex-home", bssid="A4:2B:B0:11:22:34", signal=-72, frequency=5220, width=80, center=5210,
                    mine=True, generation="5")
    networks = [home, home5] + [network(ssid=s, bssid=f"0C:8E:29:00:00:{i:02X}", signal=d, frequency=f,
                                        generation="4" if f < 3000 else "5") for i, (s, d, f) in enumerate(NEIGHBOURS)]
    for n in networks:
        n.update(_place(n))
    connection = dict(home, receive=72, send=65, security="wpa2", old_cipher=False, channel=6)
    connection["mine"] = False
    return {"system": "windows", "cable": False, "online": True, "radio": True, "connection": connection,
            "networks": networks, "denied": False, "partial": False, "gateway": "192.168.1.1"}
