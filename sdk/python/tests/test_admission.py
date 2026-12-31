"""Admission stays inside the courtesy ceilings and shares one weight copy."""

from organism_sdk.admission import decide, sample_from_pressure, ResourceSample


def _shivati(compute: float = 10.0, used: float = 2800.0, decode: float = 0.0) -> ResourceSample:
    return ResourceSample(
        vram_total_mb=24576.0,
        vram_used_mb=used,
        compute_percent=compute,
        ram_total_mb=65536.0,
        ram_used_mb=20000.0,
        video_decode_percent=decode,
    )


def test_one_thousand_slots_fit_when_the_desktop_is_quiet():
    decision = decide(_shivati(), 1000, shared_mb=50.0, slot_mb=4.0)
    assert decision.admit == 1000
    assert decision.reason == "ok"


def test_compute_ceiling_admits_nobody():
    decision = decide(_shivati(compute=65.0), 10, shared_mb=50.0, slot_mb=4.0)
    assert decision.admit == 0
    assert decision.reason == "compute"


def test_weak_card_caps_the_swarm():
    weak = ResourceSample(2048.0, 400.0, 5.0, 8192.0, 2000.0, 0.0)
    decision = decide(weak, 1000, shared_mb=50.0, slot_mb=4.0)
    assert decision.reason == "capped"
    assert 0 < decision.admit < 1000


def test_decode_yield_admits_nobody():
    decision = decide(_shivati(compute=40.0, decode=20.0), 4, shared_mb=50.0, slot_mb=4.0)
    assert decision.admit == 0
    assert decision.reason == "decode"


def test_pressure_document_maps_onto_a_sample():
    sample = sample_from_pressure(
        {
            "pace": {"compute_percent": 3.0, "video_decode_percent": 1.0},
            "gpus": [{"vram_total_mb": 24576, "vram_used_mb": 1000}],
            "memory": {"total_mb": 65536, "used_mb": 1000},
        }
    )
    assert sample.compute_percent == 3.0
    assert sample.vram_used_mb == 1000.0
    idle = sample_from_pressure(
        {"pace": {"compute_percent": 0}, "cpu": {"percent": 90}, "gpus": [{"compute_percent": 80}]}
    )
    assert idle.compute_percent == 0.0
