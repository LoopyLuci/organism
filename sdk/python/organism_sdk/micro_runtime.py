"""In-memory micro-agent slot table.

One shared weight id is recorded once. Each agent gets KV page ids and a LoRA slot id.
The table does not map GGUF bytes and does not call the GPU. Agents that do not fit
the admission decision are marked spilled instead of being loaded.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from organism_sdk.admission import Admission, ResourceSample, decide


@dataclass
class AgentSlot:
    agent_id: int
    lora_slot: int
    kv_pages: tuple[int, ...]
    spilled: bool


@dataclass
class MicroRuntime:
    shared_weight_id: str = "shared-50mb"
    shared_mb: float = 50.0
    slot_mb: float = 4.0
    weights_resident: bool = False
    agents: dict[int, AgentSlot] = field(default_factory=dict)
    next_page: int = 0

    def spawn(self, sample: ResourceSample, requested: int) -> Admission:
        decision = decide(
            sample,
            requested,
            self.shared_mb,
            self.slot_mb,
            weights_resident=self.weights_resident,
        )
        self.weights_resident = self.weights_resident or decision.admit > 0
        start = len(self.agents)
        for offset in range(decision.admit):
            agent_id = start + offset
            page = self.next_page
            self.next_page += 1
            self.agents[agent_id] = AgentSlot(agent_id, agent_id, (page,), spilled=False)
        for offset in range(requested - decision.admit):
            agent_id = start + decision.admit + offset
            self.agents[agent_id] = AgentSlot(agent_id, -1, (), spilled=True)
        return decision

    @property
    def resident_count(self) -> int:
        return sum(1 for slot in self.agents.values() if not slot.spilled)

    @property
    def spilled_count(self) -> int:
        return sum(1 for slot in self.agents.values() if slot.spilled)
