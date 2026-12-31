"""The guard stays in memory and stops a swarm that grows past its cap."""

from organism_sdk.memory_guard import allow_tool, circuit


def test_host_firewall_and_secrets_are_refused():
    assert allow_tool("read_notes") is True
    assert allow_tool("netsh advfirewall set allprofiles state off") is False
    assert allow_tool("prefix dpt_secret") is False
    assert allow_tool(r"type secret.key") is False


def test_circuit_stops_above_the_cap():
    assert circuit(1000, 10) == "run"
    assert circuit(1001, 10) == "stop"
    assert circuit(10, 10001) == "stop"
