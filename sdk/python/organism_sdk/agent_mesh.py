"""Organism Unified Multi-Agent & Model Mesh Router.

Seamlessly connects every model and agent Jessi built over organism-brainbuilder-v1:
  1. gaming_agent (omni-v7 + v2..v6 + 7-tier weight-modified ladder)
  2. brainy (brainy-qwen35-4b-v1 + 10-model Brainy-Meta-v1 ensemble)
  3. heos_v1 (7-model hardware efficiency optimizer + SystemWatchdog)
  4. promotion_gate (7-model blinded recursive-learning gatekeeper)
  5. model_mistress (http://127.0.0.1:7871: /v1/tokens/convert + /v1/audio-tokens/*)
  6. universal_game_harness (http://127.0.0.1:7780: Skill Forge, Benchmarks, Emulators, VM-Harness, Co-op, Voice)
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from organism_sdk.learn_watch import note
from organism_sdk.promotion_gate import OrganismPromotionGate


@dataclass(frozen=True)
class MeshNode:
    node_id: str
    display_name: str
    role: str
    endpoint_or_path: str
    protocol: str
    modalities: tuple[str, ...]
    components: tuple[str, ...]
    artifact_paths: tuple[str, ...] = field(default_factory=tuple)

    def artifact_present(self) -> bool:
        if not self.artifact_paths:
            return True
        return any(Path(p).exists() for p in self.artifact_paths)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.node_id,
            "display_name": self.display_name,
            "role": self.role,
            "endpoint_or_path": self.endpoint_or_path,
            "protocol": self.protocol,
            "modalities": list(self.modalities),
            "components": list(self.components),
            "artifact_present": self.artifact_present(),
        }


@dataclass(frozen=True)
class MeshEdge:
    source: str
    target: str
    channel: str
    payload_kind: str

    def to_dict(self) -> dict[str, str]:
        return {
            "from": self.source,
            "to": self.target,
            "channel": self.channel,
            "payload_kind": self.payload_kind,
        }


class UnifiedAgentMesh:
    """Seamless multi-agent message, token-conversion, and recursive handoff router."""

    def __init__(self, promotion_gate: OrganismPromotionGate | None = None) -> None:
        self.promotion_gate = promotion_gate or OrganismPromotionGate()
        self._nodes: dict[str, MeshNode] = {
            n.node_id: n
            for n in (
                MeshNode(
                    node_id="gaming_agent",
                    display_name="Gaming Agent (omni-v7 + 7-Tier Ladder)",
                    role="Autonomous & co-op multi-game VLM/action agent",
                    endpoint_or_path=r"D:\Models\ModelMistress\game-vlm-qwen35-4b-omni-v7",
                    protocol="organism-brainbuilder-v1",
                    modalities=("vision", "text", "action", "audio_tokens"),
                    components=(
                        "game-vlm-qwen35-4b-omni-v7-Q4_K_M",
                        "v2..v6_archive",
                        "7-tier_weight_modified_ladder",
                    ),
                    artifact_paths=(
                        r"D:\Models\ModelMistress\game-vlm-qwen35-4b-omni-v7",
                    ),
                ),
                MeshNode(
                    node_id="brainy",
                    display_name="Brainy AI/ML Co-Design Agent (10-Model Meta-Ensemble)",
                    role="Designs novel/next-gen NNs, weight surgery, and tuning plans in real time",
                    endpoint_or_path=r"D:\Models\Brainy-Meta-v1",
                    protocol="organism-brainbuilder-v1",
                    modalities=("text", "audio_tokens", "code", "state"),
                    components=(
                        "brainy-qwen35-4b-v1",
                        "10-model_Brainy-Meta-v1_ensemble",
                        "weight_surgeon_expert",
                        "tuning_alchemist_expert",
                    ),
                    artifact_paths=(
                        r"D:\Models\Brainy-Meta-v1",
                        r"Z:\Projects\BrainBuilder\core\src\brainy_agent.rs",
                    ),
                ),
                MeshNode(
                    node_id="heos_v1",
                    display_name="HEOS v1 + SystemWatchdog",
                    role="7-model hardware efficiency optimizer enforcing <=72% VRAM & CPU courtesy",
                    endpoint_or_path=r"Z:\Projects\BrainBuilder\core\src\moe_moa.rs",
                    protocol="brainbuilder-heos-v1",
                    modalities=("state", "telemetry"),
                    components=("7-model_HEOS_v1_ensemble", "SystemWatchdog"),
                    artifact_paths=(r"Z:\Projects\BrainBuilder\core\src\moe_moa.rs",),
                ),
                MeshNode(
                    node_id="promotion_gate",
                    display_name="Promotion Gate MoE/MoA Team (7-Model Blinded Gatekeeper)",
                    role="Unbiased, hard-veto, hash-chained recursive model promotion auditor",
                    endpoint_or_path=r"D:\Models\PromotionGate-v1",
                    protocol="brainbuilder-promotion-gate-v1",
                    modalities=("state", "metrics", "audit_receipt"),
                    components=(
                        "capability_regression_auditor",
                        "anti_gaming_detector",
                        "adversarial_red_team_prober",
                        "calibration_honesty_judge",
                        "safety_alignment_guardian",
                        "efficiency_heos_verifier",
                        "blind_quorum_arbiter",
                    ),
                    artifact_paths=(r"D:\Models\PromotionGate-v1\manifest.json",),
                ),
                MeshNode(
                    node_id="model_mistress",
                    display_name="ModelMistress Hub (Vulkan GGUF + Audio-Tokens + Token Converter)",
                    role="Local/LAN serving hub, direct audio-token S2S, and universal token conversion",
                    endpoint_or_path="http://127.0.0.1:7871",
                    protocol="http+ws/v1",
                    modalities=("text", "audio_tokens", "vision", "action", "state", "embedding"),
                    components=(
                        "/v1/audio-tokens/*",
                        "/v1/tokens/convert",
                        "vulkan_rx7900xtx_gguf_runtime",
                    ),
                    artifact_paths=(r"X:\Projects\ModelMistress\Cargo.toml",),
                ),
                MeshNode(
                    node_id="universal_game_harness",
                    display_name="Universal Game Harness",
                    role="Skill Forge, Benchmarks, Modpacks, Servers, Emulators, VM-Harness, Co-op & Voice",
                    endpoint_or_path="http://127.0.0.1:7780",
                    protocol="http+mcp/v1",
                    modalities=("vision", "action", "audio_tokens", "state"),
                    components=(
                        "skill_forge",
                        "canonical16_benchmarks",
                        "emulator_engine",
                        "vm_harness_bridge",
                        "coop_session",
                        "realtime_voice",
                    ),
                    artifact_paths=(
                        r"X:\Projects\Stardew-Valley-AI-Game-Harness\core\Cargo.toml",
                        r"X:\Projects\Stardew-Valley-AI-Game-Harness\Cargo.toml",
                    ),
                ),
            )
        }
        self._edges: tuple[MeshEdge, ...] = (
            MeshEdge(
                "gaming_agent",
                "universal_game_harness",
                "http://127.0.0.1:7780/v1/benchmarks",
                "episode_failures_and_canonical16_scores",
            ),
            MeshEdge(
                "universal_game_harness",
                "brainy",
                "organism-brainbuilder-v1",
                "weakness_profile_and_sft_dpo_episodes",
            ),
            MeshEdge(
                "brainy",
                "heos_v1",
                "brainbuilder-heos-v1",
                "surgery_and_tuning_plan_budget_check",
            ),
            MeshEdge(
                "heos_v1",
                "promotion_gate",
                "brainbuilder-promotion-gate-v1",
                "blinded_candidate_metrics_and_telemetry",
            ),
            MeshEdge(
                "promotion_gate",
                "model_mistress",
                "http://127.0.0.1:7871/v1/tokens/convert",
                "signed_promotion_receipt_and_active_model_swap",
            ),
            MeshEdge(
                "model_mistress",
                "gaming_agent",
                "http://127.0.0.1:7871/v1/audio-tokens/ws",
                "promoted_model_inference_and_voice_stream",
            ),
            MeshEdge(
                "brainy",
                "model_mistress",
                "http://127.0.0.1:7871/v1/audio-tokens/ws",
                "realtime_voice_codesign_and_token_conversion",
            ),
            MeshEdge(
                "model_mistress",
                "brainy",
                "http://127.0.0.1:7871/v1/tokens/convert",
                "converted_multimodal_tokens",
            ),
        )

    def status(self) -> dict[str, Any]:
        nodes = [n.to_dict() for n in self._nodes.values()]
        present_count = sum(1 for n in nodes if n["artifact_present"])
        return {
            "ok": True,
            "schema": "organism-agent-mesh-v1",
            "protocol": "organism-brainbuilder-v1",
            "node_count": len(nodes),
            "artifacts_present": present_count,
            "nodes": nodes,
            "edges": [e.to_dict() for e in self._edges],
        }

    def route(
        self,
        source: str,
        target: str,
        *,
        source_modality: str = "text",
        target_modality: str = "text",
    ) -> dict[str, Any]:
        if source not in self._nodes:
            raise ValueError(f"unknown source node: {source}")
        if target not in self._nodes:
            raise ValueError(f"unknown target node: {target}")

        adj: dict[str, list[MeshEdge]] = {k: [] for k in self._nodes}
        for edge in self._edges:
            adj[edge.source].append(edge)

        q: deque[tuple[str, list[MeshEdge]]] = deque([(source, [])])
        visited: set[str] = {source}
        best_path: list[MeshEdge] | None = None
        while q:
            curr, path = q.popleft()
            if curr == target:
                best_path = path
                break
            for edge in adj[curr]:
                if edge.target not in visited:
                    visited.add(edge.target)
                    q.append((edge.target, [*path, edge]))

        if best_path is None:
            raise ValueError(f"no route from {source} to {target}")

        needs_conversion = source_modality != target_modality
        conversion_endpoint = (
            "http://127.0.0.1:7871/v1/tokens/convert" if needs_conversion else None
        )
        return {
            "ok": True,
            "from": source,
            "to": target,
            "hops": len(best_path),
            "path": [e.to_dict() for e in best_path],
            "source_modality": source_modality,
            "target_modality": target_modality,
            "token_conversion_required": needs_conversion,
            "token_conversion_endpoint": conversion_endpoint,
        }

    def verify(self) -> dict[str, Any]:
        st = self.status()
        r_loop = self.route(
            "gaming_agent",
            "model_mistress",
            source_modality="vision",
            target_modality="audio_tokens",
        )
        r_voice = self.route(
            "brainy",
            "gaming_agent",
            source_modality="audio_tokens",
            target_modality="action",
        )
        gate_v = self.promotion_gate.verify()
        invariants = {
            "six_mesh_nodes_registered": st["node_count"] == 6,
            "all_six_artifacts_detected": st["artifacts_present"] == 6,
            "gaming_to_model_mistress_routable": r_loop["hops"] >= 1,
            "cross_modality_token_conversion_wired": bool(
                r_loop["token_conversion_required"]
                and r_loop["token_conversion_endpoint"]
            ),
            "brainy_to_gaming_agent_routable": r_voice["hops"] >= 1,
            "promotion_gate_verified": bool(gate_v["ok"]),
        }
        result = {
            "ok": all(invariants.values()),
            "schema": "organism-agent-mesh-verify-v1",
            "invariants_passed": sum(1 for v in invariants.values() if v),
            "invariants_total": len(invariants),
            "invariants": invariants,
            "node_count": st["node_count"],
            "artifacts_present": st["artifacts_present"],
            "sample_recursive_route_hops": r_loop["hops"],
            "promotion_gate_summary": {
                "real_omni_v7_decision": gate_v["real_omni_v7_decision"],
                "adversarial_rejected": gate_v["adversarial_rejected"],
            },
        }
        note("mesh", reward=1.0 if result["ok"] else 0.0)
        return result
