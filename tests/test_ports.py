"""Tests of "Who is using this port?"."""
import json

from pcscopio import _listening as listening
from pcscopio import ports
from pcscopio.texts import DATA
from tools.sample import ports as sample


def test_groups_addresses_and_explains_ports():
    told = ports.tell(sample.look(), "en")
    assert told["headline"] == "7 ports are waiting for connections"
    rpc = next(r for r in told["waiting"] if r["port"] == 135)
    assert rpc["addresses"] == ["0.0.0.0", "::"] and "RPC" in rpc["meaning"]
    assert "services.msc" in rpc["how"] and rpc["commands"][-1] == "Stop-Service -Name 'RpcSs'"


def test_knows_docker_pcscopio_and_hidden_programs():
    told = ports.tell(sample.look(), "es")
    by_port = {r["port"]: r for r in told["waiting"]}
    assert "docker ps" in by_port[8080]["how"]
    assert by_port[47826]["name"] == "PCscopio" and not by_port[47826]["key"]
    assert by_port[5040]["name"] == "Un programa que no puedo ver" and not by_port[5040]["key"]
    assert any("administrador" in n for n in told["notes"])


def test_connections_say_who_is_on_the_other_side():
    told = ports.tell(sample.look(), "en")
    local = next(r for r in told["talking"] if r["port"] == 50140)
    assert local["where"].startswith("Talking to Node.js") or "on this computer" in local["where"]
    assert next(r for r in told["talking"] if r["port"] == 50122)["meaning"].startswith("Web pages")


def test_linux_commands():
    data = dict(sample.look(), windows=False)
    told = ports.tell(data, "en")
    node = next(r for r in told["waiting"] if r["port"] == 5173)
    assert node["commands"] == ["ss -tanp 'sport = :5173'", "kill 8840"]


def test_well_known_ports_file():
    known = json.loads((DATA / "ports.json").read_text("utf-8"))
    for key, value in known.items():
        assert set(value) == {"en", "es"} and value["en"] and value["es"], key
    assert listening.meaning("udp", 53) and listening.meaning("tcp", 445) and not listening.meaning("udp", 445)


def test_the_sample_has_the_same_shape():
    real, data = ports.look(), sample.look()
    assert set(real) == set(data)
    for s in real["sockets"][:5]:
        assert set(s) == set(data["sockets"][0])
