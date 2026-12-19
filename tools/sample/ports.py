"""Made-up ports for the screenshots, with the shape of pcscopio.ports.look()."""
from .remote import SVCHOST, _program

OWN = 5480


def _socket(prog, port, state="listening", ip="0.0.0.0", remote_ip="", remote_port=0, protocol="tcp"):
    reach = {"0.0.0.0": "anywhere", "::": "anywhere", "127.0.0.1": "self"}.get(ip, "network")
    return {"protocol": protocol, "ip": ip, "port": port, "state": state, "remote_ip": remote_ip,
            "remote_port": remote_port, "program": prog, "reach": reach if state == "listening" else ""}


def look():
    docker = _program(3310, "com.docker.backend.exe", "C:\\Program Files\\Docker\\Docker\\resources\\"
                      "com.docker.backend.exe", "?com.docker.backend.exe", known=False, description="Docker Desktop",
                      company="Docker Inc.")
    node = _program(8840, "node.exe", "C:\\Program Files\\nodejs\\node.exe", "node")
    firefox = _program(4410, "firefox.exe", "C:\\Program Files\\Mozilla Firefox\\firefox.exe", "firefox")
    rpc = _program(1012, "svchost.exe", SVCHOST, "svchost", services=[("RpcSs", "Remote Procedure Call (RPC)")])
    system = _program(4, "System", "", "system")
    dns = _program(2210, "svchost.exe", SVCHOST, "svchost", services=[("Dnscache", "DNS Client")])
    me = _program(OWN, "python.exe", "C:\\Users\\alex\\AppData\\Local\\Programs\\Python\\Python312\\python.exe",
                  "python")
    return {"windows": True, "admin": False, "failed": False, "own": OWN, "closing": 14, "sockets": [
        _socket(rpc, 135), _socket(rpc, 135, ip="::"), _socket(system, 445), _socket(docker, 5432),
        _socket(docker, 8080), _socket(node, 5173, ip="127.0.0.1"), _socket(me, 47826, ip="127.0.0.1"),
        _socket(None, 5040), _socket(dns, 5353, protocol="udp"), _socket(dns, 5355, protocol="udp"),
        _socket(firefox, 50122, "talking", "192.168.1.34", "151.101.1.140", 443),
        _socket(firefox, 50123, "talking", "192.168.1.34", "104.16.132.229", 443),
        _socket(firefox, 50140, "talking", "127.0.0.1", "127.0.0.1", 5173),
        _socket(node, 5173, "talking", "127.0.0.1", "127.0.0.1", 50140),
    ]}
