"""Lead-model budget plus a micro-swarm, as admission arithmetic.

The lead size and a context reserve are counted once. Each micro-agent then
costs its own slot. No weights are loaded. Rows from the matrix are estimates.
"""

from __future__ import annotations

from organism_sdk.admission import Admission, ResourceSample, decide

CONTEXT_HEADROOM_MB = 1024.0
LEAD_MB = (8192.0, 6144.0, 4096.0, 2048.0, 1024.0)
MICRO_MB = (65.0, 500.0)
SWARM_SIZES = (1, 4, 16, 50, 100)


def orchestrate(
    sample: ResourceSample,
    lead_mb: float,
    micro_mb: float,
    requested: int,
    *,
    context_mb: float = CONTEXT_HEADROOM_MB,
) -> Admission:
    return decide(
        sample,
        requested,
        shared_mb=lead_mb + context_mb,
        slot_mb=micro_mb,
        weights_resident=False,
    )


def estimate_matrix(sample: ResourceSample) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for lead in LEAD_MB:
        for micro in MICRO_MB:
            for requested in SWARM_SIZES:
                decision = orchestrate(sample, lead, micro, requested)
                rows.append(
                    {
                        "kind": "estimate",
                        "models_loaded": False,
                        "lead_mb": lead,
                        "micro_mb": micro,
                        "requested": requested,
                        "admit": decision.admit,
                        "reason": decision.reason,
                    }
                )
    return rows
