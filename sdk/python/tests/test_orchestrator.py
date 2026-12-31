"""The lead reservation leaves room for a micro-swarm without loading weights."""

from organism_sdk.admission import ResourceSample
from organism_sdk.orchestrator import estimate_matrix, orchestrate


def _quiet() -> ResourceSample:
    return ResourceSample(24576.0, 2800.0, 10.0, 65536.0, 20000.0, 0.0)


def test_a_small_lead_admits_fifty_65mb_slots():
    decision = orchestrate(_quiet(), 1024.0, 65.0, 50)
    assert decision.admit == 50
    assert decision.reason == "ok"


def test_an_8gb_lead_does_not_fit_beside_a_full_500mb_swarm():
    decision = orchestrate(_quiet(), 8192.0, 500.0, 100)
    assert decision.admit < 100
    assert decision.reason == "capped"


def test_matrix_is_marked_as_an_estimate():
    rows = estimate_matrix(_quiet())
    assert len(rows) == 5 * 2 * 5
    assert rows[0]["models_loaded"] is False
    assert all(row["kind"] == "estimate" for row in rows)
