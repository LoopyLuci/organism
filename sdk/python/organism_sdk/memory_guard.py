"""In-memory tool guard and swarm circuit breaker.

This never changes the host firewall, never runs netsh, and never reads a secret file.
A refused tool name is a string decision only.
"""

from __future__ import annotations

REFUSED_MARKERS = (
    "netsh",
    "advfirewall",
    "iptables",
    "ufw ",
    "wf.msc",
    "dpt_",
    "secret.key",
    "begin private",
)


def allow_tool(name: str) -> bool:
    lowered = name.lower()
    return not any(marker in lowered for marker in REFUSED_MARKERS)


def circuit(agent_count: int, steps: int, *, cap_agents: int = 1000, cap_steps: int = 10000) -> str:
    if agent_count > cap_agents or steps > cap_steps or agent_count < 0 or steps < 0:
        return "stop"
    return "run"
