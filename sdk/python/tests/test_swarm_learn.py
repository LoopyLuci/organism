"""Swarm rewards stay in memory and can publish one bus line."""

import json
from pathlib import Path

from organism_sdk.swarm_learn import SwarmLearning


def test_individual_and_swarm_means_share_one_buffer():
    learning = SwarmLearning()
    learning.observe(1, 1.0)
    learning.observe(1, 3.0)
    learning.observe(2, 0.0)
    assert learning.individual_mean(1) == 2.0
    assert learning.individual_mean(2) == 0.0
    assert learning.swarm_mean() == 4.0 / 3.0


def test_adapter_moves_toward_the_reward_and_replay_keeps_the_skill():
    learning = SwarmLearning()
    learning.observe(3, 1.0, skill="wait")
    assert learning.adapters[3][0] == 0.05
    assert learning.replay(1)[0].skill == "wait"
    learning.observe(3, -4.0)
    assert round(learning.adapters[3][0], 4) == -0.0025
    assert max(learning.adapters[3]) <= 1.0
    assert min(learning.adapters[3]) >= -1.0


def test_a_negative_mean_holds_without_promotion():
    learning = SwarmLearning()
    learning.observe(1, -0.2)
    assert learning.consider() == "hold"


def test_a_positive_mean_asks_the_gate_without_a_ledger_write():
    learning = SwarmLearning()
    learning.observe(1, 0.4, skill="observe_wait")
    assert learning.consider() in ("PROMOTED", "REJECTED")


def test_publish_writes_one_line(tmp_path: Path, monkeypatch) -> None:
    path = tmp_path / "learn_bus.ndjson"
    monkeypatch.setenv("LUCI_LEARN_BUS", str(path))
    learning = SwarmLearning()
    learning.observe(7, 0.5)
    learning.publish()
    sample = json.loads(path.read_text(encoding="utf-8").strip())
    assert sample["src"] == "organism"
    assert sample["kind"] == "swarm"
    assert sample["reward"] == 0.5
