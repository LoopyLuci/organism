"""A thousand micro-agents are slot records, not a thousand weight copies."""

from organism_sdk.admission import ResourceSample
from organism_sdk.micro_runtime import MicroRuntime


def _quiet() -> ResourceSample:
    return ResourceSample(24576.0, 2800.0, 10.0, 65536.0, 20000.0, 0.0)


def test_one_thousand_quiet_agents_share_one_weight_id():
    runtime = MicroRuntime()
    decision = runtime.spawn(_quiet(), 1000)
    assert decision.admit == 1000
    assert runtime.resident_count == 1000
    assert runtime.spilled_count == 0
    assert runtime.shared_weight_id == "shared-50mb"
    pages = {page for slot in runtime.agents.values() for page in slot.kv_pages}
    assert len(pages) == 1000


def test_one_thousand_slots_finish_in_under_a_second():
    import time

    runtime = MicroRuntime()
    started = time.perf_counter()
    decision = runtime.spawn(_quiet(), 1000)
    elapsed = time.perf_counter() - started
    assert decision.admit == 1000
    assert elapsed < 1.0


def test_a_hot_gpu_spills_every_agent():
    hot = ResourceSample(24576.0, 2800.0, 70.0, 65536.0, 20000.0, 0.0)
    runtime = MicroRuntime()
    decision = runtime.spawn(hot, 1000)
    assert decision.admit == 0
    assert runtime.resident_count == 0
    assert runtime.spilled_count == 1000
    assert runtime.weights_resident is False
