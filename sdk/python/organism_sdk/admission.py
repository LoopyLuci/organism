"""Safe elastic admission. Pure arithmetic. It does not load weights or use the GPU.

Ceilings follow the standing courtesy rule: GPU compute stays at or below 65 percent
and VRAM at or below 72 percent. Shared weights are counted once. Each extra agent
costs one KV slot, not another copy of the weights.
"""

from __future__ import annotations

from dataclasses import dataclass

COMPUTE_CEILING_PERCENT = 65.0
VRAM_CEILING_PERCENT = 72.0
DECODE_YIELD_PERCENT = 20.0
RAM_CEILING_FRACTION = 0.85


@dataclass(frozen=True)
class ResourceSample:
    vram_total_mb: float
    vram_used_mb: float
    compute_percent: float
    ram_total_mb: float
    ram_used_mb: float
    video_decode_percent: float = 0.0


@dataclass(frozen=True)
class Admission:
    admit: int
    reason: str
    headroom_mb: float


def decide(
    sample: ResourceSample,
    requested: int,
    shared_mb: float,
    slot_mb: float,
    *,
    weights_resident: bool = False,
) -> Admission:
    """How many new agents fit. Never returns more than requested, and never raises load."""
    ceiling = sample.vram_total_mb * (VRAM_CEILING_PERCENT / 100.0)
    headroom = ceiling - sample.vram_used_mb
    if requested < 0 or shared_mb < 0 or slot_mb <= 0 or sample.vram_total_mb < 0:
        return Admission(0, "bad_request", headroom)
    if sample.compute_percent >= COMPUTE_CEILING_PERCENT:
        return Admission(0, "compute", headroom)
    used_pct = 0.0 if sample.vram_total_mb <= 0 else (100.0 * sample.vram_used_mb / sample.vram_total_mb)
    if used_pct >= VRAM_CEILING_PERCENT:
        return Admission(0, "vram", headroom)
    if sample.video_decode_percent >= DECODE_YIELD_PERCENT and sample.compute_percent >= 40.0:
        return Admission(0, "decode", headroom)
    if sample.ram_total_mb > 0 and (sample.ram_used_mb / sample.ram_total_mb) >= RAM_CEILING_FRACTION:
        return Admission(0, "ram", headroom)
    budget = headroom if weights_resident else headroom - shared_mb
    if budget <= 0:
        return Admission(0, "headroom", headroom)
    slots = int(budget // slot_mb)
    admit = max(0, min(requested, slots))
    reason = "ok" if admit == requested else "capped"
    return Admission(admit, reason, headroom)


def sample_from_pressure(body: dict) -> ResourceSample:
    """Read a SystemWatchdog pressure document. Missing numbers become zero."""
    pace = body.get("pace") if isinstance(body.get("pace"), dict) else {}
    gpus = body.get("gpus") if isinstance(body.get("gpus"), list) else []
    gpu = gpus[0] if gpus and isinstance(gpus[0], dict) else {}
    memory = body.get("memory") if isinstance(body.get("memory"), dict) else {}
    if "compute_percent" in pace:
        compute = _num(pace.get("compute_percent"))
    else:
        compute = _num(gpu.get("compute_percent"))
    return ResourceSample(
        vram_total_mb=_num(gpu.get("vram_total_mb")),
        vram_used_mb=_num(gpu.get("vram_used_mb")),
        compute_percent=compute,
        ram_total_mb=_num(memory.get("total_mb")),
        ram_used_mb=_num(memory.get("used_mb")),
        video_decode_percent=_num(pace.get("video_decode_percent"), _num(gpu.get("video_decode_percent"))),
    )


def _num(*values: object) -> float:
    for value in values:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return float(value)
    return 0.0
