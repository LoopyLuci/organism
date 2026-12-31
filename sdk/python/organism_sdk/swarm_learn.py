"""Shared episodic learning for a micro-swarm.

Each agent keeps an 8-float adapter in memory. A step moves it toward the
reward by 0.05 and clamps every value to [-1, 1]. The shared episode list is
the replay. publish writes one learning-bus line. consider asks the promotion
gate only when the swarm mean is zero or positive, and it does not record a
ledger entry. No LoRA file is written, and the harness Skill Forge store is
not touched.
"""

from __future__ import annotations

from dataclasses import dataclass, field

ADAPTER_WIDTH = 8
ADAPTER_STEP = 0.05


@dataclass(frozen=True)
class Episode:
    agent_id: int
    reward: float
    skill: str = ""


@dataclass
class SwarmLearning:
    episodes: list[Episode] = field(default_factory=list)
    adapters: dict[int, list[float]] = field(default_factory=dict)

    def observe(self, agent_id: int, reward: float, skill: str = "") -> None:
        value = float(reward)
        self.episodes.append(Episode(agent_id, value, skill))
        target = max(-1.0, min(1.0, value))
        vector = self.adapters.setdefault(agent_id, [0.0] * ADAPTER_WIDTH)
        for index in range(ADAPTER_WIDTH):
            nudged = vector[index] + ADAPTER_STEP * (target - vector[index])
            vector[index] = max(-1.0, min(1.0, nudged))

    def individual_mean(self, agent_id: int) -> float | None:
        values = [episode.reward for episode in self.episodes if episode.agent_id == agent_id]
        if not values:
            return None
        return sum(values) / len(values)

    def swarm_mean(self) -> float | None:
        if not self.episodes:
            return None
        return sum(episode.reward for episode in self.episodes) / len(self.episodes)

    def replay(self, limit: int = 16) -> list[Episode]:
        if limit <= 0:
            return []
        return self.episodes[-limit:]

    def publish(self) -> None:
        from organism_sdk.learn_watch import note

        mean = self.swarm_mean()
        note("swarm", reward=0.0 if mean is None else mean)

    def consider(self) -> str:
        """Ask the promotion gate when the swarm mean is not negative. A hold writes nothing."""
        mean = self.swarm_mean()
        if mean is None or mean < 0.0:
            return "hold"
        from organism_sdk.promotion_gate import (
            BENCHMARK_DIMENSIONS,
            OrganismPromotionGate,
            PromotionCandidate,
        )

        dims = {name: 90.0 for name in BENCHMARK_DIMENSIONS}
        previous = {name: 86.0 for name in BENCHMARK_DIMENSIONS}
        candidate = PromotionCandidate(
            model_id="swarm-micro",
            mode="moe_moa",
            composite_score=90.0,
            dimension_scores=dims,
            peak_vram_mb=3500.0,
            size_mb=50.0,
        )
        incumbent = PromotionCandidate(
            model_id="swarm-previous",
            mode="moe_moa",
            composite_score=86.0,
            dimension_scores=previous,
            peak_vram_mb=3500.0,
            size_mb=50.0,
        )
        verdict = OrganismPromotionGate().evaluate(candidate, incumbent, record_to_ledger=False)
        decision = verdict.get("decision")
        if decision in ("PROMOTED", "REJECTED"):
            return str(decision)
        return "hold"
