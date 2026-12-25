"""Organism Distributed Ultra-Scale Orchestrator & Compositional Expert Federation.

Plans distributed federated expert placement across local GPUs (default: Shivati RX 7900 XTX
with 72% desktop-courtesy VRAM cap), RAM/NVMe offload tiers, and multi-node clusters using
Python arbitrary-precision int accounting (zero overflow at 10^303 centillion and beyond).

Strictly separates:
  - physical_stored_params: real weights stored on GPU/RAM/NVMe/cluster nodes
  - active_per_token_params: weights evaluated per forward token
  - virtual_compositional_params: addressable combinatorial space via hierarchical sparse
    expert routing and dynamic LoRA/adapter composition
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

SCHEMA_VERSION = "organism-brainbuilder-v1"
SCALE_ENGINE_VERSION = "organism-scale-v1"
OBSERVABLE_UNIVERSE_ATOM_EXP = 80


def parse_scale_int(raw: str) -> int:
    """Parse human, decimal, or scientific parameter counts into arbitrary-precision int."""
    cleaned = raw.strip().replace(",", "").replace("_", "").lower()
    if not cleaned:
        raise ValueError("empty scale string")
    if cleaned == "centillion":
        return 10**303
    if cleaned.endswith("centillion"):
        prefix = cleaned[: -len("centillion")].strip() or "1"
        return _mantissa_pow10(prefix, 303)
    if "10^" in cleaned:
        left, right = cleaned.split("10^", 1)
        mant = left.strip().rstrip("*").strip() or "1"
        return _mantissa_pow10(mant, int(right.strip()))
    if "e" in cleaned:
        mant, exp_s = cleaned.split("e", 1)
        return _mantissa_pow10(mant.strip(), int(exp_s.strip().lstrip("+")))
    for suf, exp in (("qi", 18), ("qa", 15), ("t", 12), ("b", 9), ("m", 6), ("k", 3)):
        if cleaned.endswith(suf):
            num = cleaned[: -len(suf)].strip()
            return _mantissa_pow10(num, exp)
    return int(cleaned)


def _mantissa_pow10(mantissa: str, exp: int) -> int:
    if "." in mantissa:
        whole, frac = mantissa.split(".", 1)
        digits = (whole + frac).lstrip("0") or "0"
        shift = exp - len(frac)
        if shift >= 0:
            return int(int(digits) * (10**shift))
        keep = max(0, len(digits) + shift)
        return int(digits[:keep] or "0")
    return int(int(mantissa) * (10**exp))


def format_scale_int(val: int) -> str:
    """Format an arbitrary-precision int into concise human-readable scale notation."""
    if val <= 0:
        return "0"
    s = str(val)
    exp = len(s) - 1
    if exp >= 303:
        sci = f"{s[0]}.{s[1:3].ljust(2, '0')}e{exp}"
        if exp == 303:
            return f"{sci} ({s[0]}.{s[1:3].ljust(2, '0')} centillion)"
        return f"{sci} (10^{exp}, beyond centillion)"
    for tier_exp, unit in ((18, "Qi"), (15, "Qa"), (12, "T"), (9, "B"), (6, "M"), (3, "K")):
        if exp >= tier_exp:
            int_len = len(s) - tier_exp
            frac = s[int_len : int_len + 2].ljust(2, "0")
            return f"{s[:int_len]}.{frac}{unit}"
    return s


@dataclass(frozen=True)
class HardwareNode:
    """Physical compute node participating in federated expert placement."""

    node_id: str
    gpu_model: str
    gpu_count: int
    vram_per_gpu_gb: float
    usable_vram_fraction: float
    ram_gb: float
    nvme_gb: float
    priority_class: str = "BelowNormal"

    @property
    def usable_vram_gb(self) -> float:
        return round(self.gpu_count * self.vram_per_gpu_gb * self.usable_vram_fraction, 2)

    @classmethod
    def shivati(cls) -> HardwareNode:
        """Shivati local workstation: RX 7900 XTX (24 GB, 72% desktop-courtesy cap)."""
        return cls(
            node_id="shivati-local",
            gpu_model="AMD Radeon RX 7900 XTX",
            gpu_count=1,
            vram_per_gpu_gb=24.0,
            usable_vram_fraction=0.72,
            ram_gb=64.0,
            nvme_gb=4000.0,
            priority_class="BelowNormal",
        )

    @classmethod
    def cluster_worker(cls, idx: int) -> HardwareNode:
        """Standard remote 8x80GB cluster worker node."""
        return cls(
            node_id=f"cluster-node-{idx:02d}",
            gpu_model="8x80GB Accelerator",
            gpu_count=8,
            vram_per_gpu_gb=80.0,
            usable_vram_fraction=0.90,
            ram_gb=1024.0,
            nvme_gb=16000.0,
            priority_class="Normal",
        )


@dataclass(frozen=True)
class ExpertBankEntry:
    """Specialized model, micro-tier, or LoRA expert registered in Organism federation."""

    expert_id: str
    role: str
    params: int
    size_gb: float
    precision_bits: int = 4
    tier: str = "specialist"
    is_adapter: bool = False


def default_expert_bank() -> list[ExpertBankEntry]:
    """Default Organism/BrainBuilder expert bank: omni-v7, 7-tier micro-models, HEOS."""
    return [
        ExpertBankEntry("omni-v7-4b", "primary_gaming_vlm", 4_000_000_000, 2.50, 4, "anchor"),
        ExpertBankEntry("tier-8gb-14b", "high_reasoning_tier", 14_000_000_000, 8.00, 4, "ladder"),
        ExpertBankEntry("tier-6gb-9b", "balanced_reasoning_tier", 9_000_000_000, 6.00, 4, "ladder"),
        ExpertBankEntry("tier-4gb-7b", "fast_reasoning_tier", 7_000_000_000, 4.00, 4, "ladder"),
        ExpertBankEntry("tier-2gb-3b", "compact_desktop_tier", 3_000_000_000, 2.00, 4, "ladder"),
        ExpertBankEntry("tier-1gb-1.5b", "mobile_edge_tier", 1_500_000_000, 1.00, 4, "ladder"),
        ExpertBankEntry("tier-500mb-0.8b", "ultra_fast_tier", 800_000_000, 0.50, 4, "ladder"),
        ExpertBankEntry("tier-50mb-75m", "micro_reflex_tier", 75_000_000, 0.05, 4, "ladder"),
        ExpertBankEntry("heos-efficiency-router", "hardware_optimizer", 500_000_000, 0.35, 4, "heos"),
        ExpertBankEntry(
            "lora-combat-specialist", "combat_adapter", 48_000_000, 0.09, 16, "adapter", True
        ),
        ExpertBankEntry(
            "lora-planner-specialist", "planner_adapter", 48_000_000, 0.09, 16, "adapter", True
        ),
        ExpertBankEntry(
            "lora-voice-s2s-bridge", "audio_token_adapter", 64_000_000, 0.12, 16, "adapter", True
        ),
    ]


@dataclass
class CompositionalExpertFederation:
    """Plans distributed expert placement & arbitrary-scale hierarchical composition."""

    nodes: list[HardwareNode] = field(default_factory=lambda: [HardwareNode.shivati()])
    experts: list[ExpertBankEntry] = field(default_factory=default_expert_bank)

    @classmethod
    def for_hardware(
        cls, hardware: str = "shivati", extra_nodes: int = 0
    ) -> CompositionalExpertFederation:
        hw = hardware.strip().lower()
        if hw in ("cluster", "distributed", "hpc"):
            count = max(extra_nodes, 8)
            nodes = [HardwareNode.shivati()] + [
                HardwareNode.cluster_worker(i + 1) for i in range(count)
            ]
        elif hw in ("multi-gpu", "multi_gpu", "8x80"):
            nodes = [HardwareNode.cluster_worker(1)]
        else:
            nodes = [HardwareNode.shivati()] + [
                HardwareNode.cluster_worker(i + 1) for i in range(max(0, extra_nodes))
            ]
        return cls(nodes=nodes, experts=default_expert_bank())

    def total_usable_vram_gb(self) -> float:
        return round(sum(n.usable_vram_gb for n in self.nodes), 2)

    def total_ram_gb(self) -> float:
        return round(sum(n.ram_gb for n in self.nodes), 2)

    def total_nvme_gb(self) -> float:
        return round(sum(n.nvme_gb for n in self.nodes), 2)

    def plan_scale(
        self,
        target_params_raw: str,
        *,
        base_params_raw: str = "4B",
        top_k: int = 2,
        precision_bits: int = 4,
    ) -> dict[str, Any]:
        """Build a scientifically honest federated scale plan with arbitrary-precision ints."""
        base_params = parse_scale_int(base_params_raw)
        target_params = parse_scale_int(target_params_raw)
        if base_params <= 0:
            raise ValueError("base_params must be > 0")
        if target_params < base_params:
            raise ValueError("target_params must be >= base_params")

        bytes_per_param = max(2, min(32, precision_bits)) / 8.0
        usable_vram = self.total_usable_vram_gb()
        total_ram = self.total_ram_gb()
        total_nvme = self.total_nvme_gb()

        # Max physically storable params across the federated cluster (VRAM + 75% RAM + 75% NVMe)
        max_phys_bytes = (usable_vram + total_ram * 0.75 + total_nvme * 0.75) * 1e9
        max_phys_params = max(1, int(max_phys_bytes / bytes_per_param))

        bank_params = sum(e.params for e in self.experts)
        exceeds_universe = (len(str(target_params)) - 1) >= OBSERVABLE_UNIVERSE_ATOM_EXP
        exceeds_hardware = target_params > max_phys_params

        if exceeds_universe or exceeds_hardware:
            physical_stored = min(max_phys_params, max(bank_params, base_params * 8))
            requires_virtual = True
        else:
            physical_stored = max(target_params, bank_params)
            requires_virtual = False

        # Active per-token params stay bounded by base anchor + top-k adapter/specialist routing
        active_per_token = base_params + (base_params // 8) * max(1, min(top_k, 4))

        # Hierarchical routing tree levels needed so virtual_compositional >= target_params
        branching = 1000  # 10^3 compositional paths per routing level
        if target_params <= physical_stored:
            levels = 1
            virtual_compositional = physical_stored
        else:
            target_exp = len(str(target_params)) - 1
            phys_exp = len(str(physical_stored)) - 1
            needed_exp = max(0, target_exp - phys_exp)
            levels = max(1, (needed_exp + 2) // 3)
            virtual_compositional = physical_stored * (branching**levels)

        physical_storage_gb = round((physical_stored * bytes_per_param) / 1e9, 2)
        active_vram_gb = round(((active_per_token * bytes_per_param) / 1e9) * 1.15, 2)
        ram_offload_gb = round(
            min(max(0.0, physical_storage_gb - usable_vram), total_ram * 0.70), 2
        )
        nvme_offload_gb = round(max(0.0, physical_storage_gb - usable_vram - ram_offload_gb), 2)

        placement = self._assign_placement(usable_vram, total_ram)

        honesty_note = (
            f"Physically storing {format_scale_int(target_params)} dense weights exceeds "
            f"the ~10^80 atoms in the observable universe. Organism anchors "
            f"{format_scale_int(physical_stored)} physical federated weights "
            f"({format_scale_int(active_per_token)} active per token, {active_vram_gb} GB VRAM "
            f"under {usable_vram} GB courtesy budget) and addresses "
            f"{format_scale_int(virtual_compositional)} virtual compositional capacity via "
            f"{levels}-level hierarchical expert/LoRA federation."
            if exceeds_universe
            else f"Federated placement anchors {format_scale_int(physical_stored)} physical weights "
            f"({format_scale_int(active_per_token)} active per token) across {len(self.nodes)} "
            f"node(s) with {format_scale_int(virtual_compositional)} addressable capacity."
        )

        return {
            "ok": True,
            "schema_version": SCHEMA_VERSION,
            "scale_engine_version": SCALE_ENGINE_VERSION,
            "nodes": [asdict(n) for n in self.nodes],
            "accounting": {
                "base_physical_params": str(base_params),
                "base_physical_human": format_scale_int(base_params),
                "target_requested_params": str(target_params),
                "target_requested_human": format_scale_int(target_params),
                "physical_stored_params": str(physical_stored),
                "physical_stored_human": format_scale_int(physical_stored),
                "active_per_token_params": str(active_per_token),
                "active_per_token_human": format_scale_int(active_per_token),
                "virtual_compositional_params": str(virtual_compositional),
                "virtual_compositional_human": format_scale_int(virtual_compositional),
                "virtual_compositional_digits": len(str(virtual_compositional)),
                "requires_compositional_virtualization": requires_virtual,
                "scientific_honesty_note": honesty_note,
            },
            "hierarchy": {
                "levels": levels,
                "branching_factor": branching,
                "active_top_k": top_k,
                "registered_experts": len(self.experts),
            },
            "memory_budget": {
                "precision_bits": precision_bits,
                "physical_storage_gb": physical_storage_gb,
                "active_vram_gb": active_vram_gb,
                "usable_vram_budget_gb": usable_vram,
                "ram_offload_gb": ram_offload_gb,
                "nvme_offload_gb": nvme_offload_gb,
                "within_vram_courtesy_cap": active_vram_gb <= usable_vram,
            },
            "placement_tiers": placement,
        }

    def _assign_placement(self, usable_vram_gb: float, total_ram_gb: float) -> dict[str, list[str]]:
        """Place experts across GPU VRAM -> RAM hot cache -> NVMe cold shards."""
        gpu_resident: list[str] = []
        ram_hot_cache: list[str] = []
        nvme_cold_shards: list[str] = []

        vram_used = 0.0
        ram_used = 0.0
        priority_order = {"anchor": 0, "heos": 1, "adapter": 2, "ladder": 3, "specialist": 4}
        ordered = sorted(
            self.experts,
            key=lambda e: (priority_order.get(e.tier, 9), e.size_gb),
        )
        for exp in ordered:
            if vram_used + exp.size_gb <= usable_vram_gb * 0.85:
                gpu_resident.append(exp.expert_id)
                vram_used += exp.size_gb
            elif ram_used + exp.size_gb <= total_ram_gb * 0.65:
                ram_hot_cache.append(exp.expert_id)
                ram_used += exp.size_gb
            else:
                nvme_cold_shards.append(exp.expert_id)

        return {
            "gpu_resident": gpu_resident,
            "ram_hot_cache": ram_hot_cache,
            "nvme_cold_shards": nvme_cold_shards,
        }

    def federate(self, target_params_raw: str = "1e303", top_k: int = 2) -> dict[str, Any]:
        """Produce a live compositional routing table over the registered expert bank."""
        plan = self.plan_scale(target_params_raw, top_k=top_k)
        routes = [
            {
                "domain": "primary_multimodal_gaming",
                "anchor": "omni-v7-4b",
                "active_adapters": ["lora-combat-specialist", "lora-planner-specialist"],
                "fallback_micro_tier": "tier-500mb-0.8b",
            },
            {
                "domain": "realtime_audio_token_voice",
                "anchor": "omni-v7-4b",
                "active_adapters": ["lora-voice-s2s-bridge"],
                "fallback_micro_tier": "tier-50mb-75m",
            },
            {
                "domain": "deep_reasoning_offload",
                "anchor": "tier-8gb-14b",
                "active_adapters": ["lora-planner-specialist"],
                "fallback_micro_tier": "tier-4gb-7b",
            },
            {
                "domain": "heos_hardware_balance",
                "anchor": "heos-efficiency-router",
                "active_adapters": [],
                "fallback_micro_tier": "tier-50mb-75m",
            },
        ]
        return {
            "ok": True,
            "schema_version": SCHEMA_VERSION,
            "scale_engine_version": SCALE_ENGINE_VERSION,
            "target_requested_human": plan["accounting"]["target_requested_human"],
            "virtual_compositional_human": plan["accounting"]["virtual_compositional_human"],
            "physical_stored_human": plan["accounting"]["physical_stored_human"],
            "active_per_token_human": plan["accounting"]["active_per_token_human"],
            "placement_tiers": plan["placement_tiers"],
            "routing_table": routes,
            "courtesy_vram_guard": plan["memory_budget"]["within_vram_courtesy_cap"],
        }

    def verify(self, target_params_raw: str = "1e303") -> dict[str, Any]:
        """Verify mathematical, physical-honesty, and VRAM-courtesy invariants."""
        plan = self.plan_scale(target_params_raw)
        acc = plan["accounting"]
        mem = plan["memory_budget"]
        virt_int = int(acc["virtual_compositional_params"])
        target_int = int(acc["target_requested_params"])
        phys_int = int(acc["physical_stored_params"])
        active_int = int(acc["active_per_token_params"])

        checks: dict[str, bool] = {
            "schema_matches_organism_brainbuilder_v1": plan["schema_version"] == SCHEMA_VERSION,
            "virtual_capacity_meets_or_exceeds_target": virt_int >= target_int,
            "physical_weights_bounded_below_universe_limit": (
                len(str(phys_int)) - 1 < OBSERVABLE_UNIVERSE_ATOM_EXP
            ),
            "active_params_le_physical_params": active_int <= phys_int,
            "within_vram_courtesy_cap": bool(mem["within_vram_courtesy_cap"]),
            "exact_bigint_decimal_roundtrip": str(virt_int) == acc["virtual_compositional_params"],
        }
        return {
            "ok": all(checks.values()),
            "schema_version": SCHEMA_VERSION,
            "checks": checks,
            "summary": {
                "target": acc["target_requested_human"],
                "physical": acc["physical_stored_human"],
                "active": acc["active_per_token_human"],
                "virtual": acc["virtual_compositional_human"],
                "active_vram_gb": mem["active_vram_gb"],
                "usable_vram_budget_gb": mem["usable_vram_budget_gb"],
            },
        }
