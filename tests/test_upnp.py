"""Tests of "Router ports": a made-up router on this computer answers like a real one."""
import http.server
import ipaddress
import threading

import pytest

from pcscopio import texts, upnp
from tools.sample import upnp as sample

DESCRIPTION = b"""<?xml version="1.0"?>
<root xmlns="urn:schemas-upnp-org:device-1-0"><device>
<deviceType>urn:schemas-upnp-org:device:InternetGatewayDevice:1</deviceType>
<friendlyName>Test Router</friendlyName><manufacturer>Maker</manufacturer><modelName>R1</modelName>
<deviceList><device><deviceList><device><serviceList><service>
<serviceType>urn:schemas-upnp-org:service:WANIPConnection:1</serviceType>
<controlURL>/ctl/IPConn</controlURL></service>
<service><serviceType>urn:schemas-upnp-org:service:WANIPConnection:1</serviceType>
<controlURL>http://203.0.113.9/elsewhere</controlURL></service>
</serviceList></device></deviceList></device></deviceList></device></root>"""
ENTRIES = [("3389", "TCP", "192.168.1.50", "Remote"), ("51413", "UDP", "192.168.1.23", "Torrent")]


def _answer(action, values):
    body = "".join(f"<{k}>{v}</{k}>" for k, v in values.items())
    return (f'<?xml version="1.0"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/"><s:Body>'
            f'<u:{action}Response xmlns:u="urn:schemas-upnp-org:service:WANIPConnection:1">{body}'
            f'</u:{action}Response></s:Body></s:Envelope>').encode()


class Router(http.server.BaseHTTPRequestHandler):
    actions = []

    def log_message(self, *args):
        pass

    def _send(self, status, body):
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self._send(200, DESCRIPTION)

    def do_POST(self):
        action = self.headers["SOAPAction"].strip('"').split("#")[1]
        request = self.rfile.read(int(self.headers["Content-Length"])).decode()
        Router.actions.append(action)
        if action == "GetExternalIPAddress":
            return self._send(200, _answer(action, {"NewExternalIPAddress": "81.20.3.4"}))
        if action == "GetStatusInfo":
            return self._send(200, _answer(action, {"NewConnectionStatus": "Connected"}))
        index = int(request.split("<NewPortMappingIndex>")[1].split("<")[0])
        if index >= len(ENTRIES):
            return self._send(500, b"<s:Envelope><errorCode>713</errorCode></s:Envelope>")
        port, proto, client, name = ENTRIES[index]
        self._send(200, _answer(action, {"NewRemoteHost": "", "NewExternalPort": port, "NewProtocol": proto,
                                         "NewInternalPort": port, "NewInternalClient": client, "NewEnabled": "1",
                                         "NewPortMappingDescription": name, "NewLeaseDuration": "0"}))


@pytest.fixture
def router():
    server = http.server.HTTPServer(("127.0.0.1", 0), Router)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    Router.actions = []
    yield f"http://127.0.0.1:{server.server_port}/desc.xml"
    server.shutdown()
    server.server_close()


def test_reads_the_ports_of_a_router(router, monkeypatch):
    monkeypatch.setattr(upnp.devices, "_neighbours", lambda: [])
    data = {"mappings": [], "public": None, "status": None, "capped": False, "problem": None}
    upnp._ask_router(data, "127.0.0.1", router, True)
    assert data["problem"] is None and data["router"]["name"] == "Test Router"
    assert data["public"] == {"kind": "public", "masked": "81.•.•.•"} and data["status"] == "Connected"
    assert [(m["external"], m["client"], m["description"]) for m in data["mappings"]] == [
        (3389, "192.168.1.50", "Remote"), (51413, "192.168.1.23", "Torrent")]
    assert set(Router.actions) <= set(upnp.READ_ONLY)
    told = upnp.tell(dict(sample.look(), **data), "en")
    assert told["level"] == "warning" and "3389" in told["mappings"][0]["port"] and told["mappings"][0]["risk"]
    assert "81.20.3.4" not in str(told)


def test_never_asks_anything_that_changes_the_router():
    for action in ("AddPortMapping", "DeletePortMapping", "SetConnectionType", "ForceTermination"):
        with pytest.raises(ValueError):
            upnp._soap("http://192.168.1.1/ctl", "urn:schemas-upnp-org:service:WANIPConnection:1", action)


def test_only_routers_of_its_own_network():
    network = ipaddress.ip_network("192.168.1.0/24")
    answer = (b"HTTP/1.1 200 OK\r\nST: urn:schemas-upnp-org:device:InternetGatewayDevice:1\r\n"
              b"LOCATION: http://%s:5000/rootDesc.xml\r\n\r\n")
    assert upnp.accepted(answer % b"192.168.1.1", "192.168.1.1", network) == "http://192.168.1.1:5000/rootDesc.xml"
    assert upnp.accepted(answer % b"192.168.1.1", "192.168.1.7", network) is None  # points somewhere else
    assert upnp.accepted(answer % b"10.0.0.1", "10.0.0.1", network) is None        # outside this network
    assert upnp.accepted(answer % b"81.20.3.4", "81.20.3.4", None) is None
    assert upnp.accepted(answer.replace(b"InternetGatewayDevice", b"MediaRenderer") % b"192.168.1.1",
                         "192.168.1.1", network) is None
    assert upnp.accepted(answer.replace(b"http:", b"https:") % b"192.168.1.1", "192.168.1.1", network) is None


def test_refuses_dangerous_xml_and_foreign_control_addresses():
    assert upnp.parse(b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><x>&a;</x>') is None
    assert upnp.parse("<x/>".encode("utf-16")) is None
    assert upnp.parse(b"<x>" + b"a" * upnp.LARGEST + b"</x>") is None
    root = upnp.parse(DESCRIPTION)
    assert upnp.control_urls(root, "http://192.168.1.1:5000/desc.xml", "192.168.1.1") == [
        ("urn:schemas-upnp-org:service:WANIPConnection:1", "http://192.168.1.1:5000/ctl/IPConn")]


def test_public_address_is_never_whole():
    assert upnp.public("81.20.3.4") == {"kind": "public", "masked": "81.•.•.•"}
    assert upnp.public("100.70.1.2")["kind"] == "shared" and upnp.public("192.168.0.2")["kind"] == "private"
    assert upnp.public("0.0.0.0")["kind"] == "none" and upnp.public("rubbish")["kind"] == "unknown"


def test_refuses_public_networks_and_says_when_nobody_answers(monkeypatch):
    monkeypatch.setattr(upnp._homenet, "active", lambda: {"name": "x", "ip": "81.20.3.4", "prefix": 24, "mac": "",
                                                           "gateway": "81.20.3.1", "wifi": True, "guid": ""})
    monkeypatch.setattr(upnp, "_search", lambda ip, network: pytest.fail("it asked a public network"))
    assert upnp.look()["refused"] == "not_private"
    monkeypatch.setattr(upnp._homenet, "active", lambda: {"name": "x", "ip": "192.168.1.5", "prefix": 24, "mac": "",
                                                           "gateway": "192.168.1.1", "wifi": True, "guid": ""})
    monkeypatch.setattr(upnp, "_search", lambda ip, network: ({}, 0))
    told = upnp.tell(upnp.look(), "es")
    assert told["level"] == "unknown" and "desactivado" in told["summary"]
    assert "proteg" not in str(told).lower() and "segur" not in told["summary"].lower()


def test_the_sample_in_words():
    told = upnp.tell(sample.look(), "es")
    assert "4" in told["headline"] and told["level"] == "warning"
    assert told["mappings"][0]["risk"] and told["mappings"][-1]["who"] == "este ordenador"


def test_both_languages_have_the_same_keys():
    en = {k for k in texts.texts("en") if k.startswith("upnp.")}
    assert en == {k for k in texts.texts("es") if k.startswith("upnp.")}
