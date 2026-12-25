"""Tests for Organism native Brainy AI/ML meta-agent."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from organism_sdk.brainy_agent import (
    BRAINY_MAIN_MODEL,
    BRAINY_SCHEMA_VERSION,
    BRAINY_SPECIALISTS,
    BrainyArchitectureRequest,
    OrganismBrainyAgent,
)
from organism_sdk.cli import main as cli_main


def test_brainy_status_lists_all_ten_meta_specialists(tmp_path: Path) -> None:
    agent = OrganismBrainyAgent(meta_dir=tmp_path)
    st = agent.status()
    assert st["ok"] is True
    assert st["schema_version"] == BRAINY_SCHEMA_VERSION
    assert st["main_model"] == BRAINY_MAIN_MODEL
    assert st["specialists_total"] == 10
    assert st["specialists_present"] == 0
    assert len(BRAINY_SPECIALISTS) == 10
    assert st["voice"]["text_in_hot_path"] is False


def test_brainy_design_centillion_and_micro_models(tmp_path: Path) -> None:
    agent = OrganismBrainyAgent(meta_dir=tmp_path)

    cent = agent.design(
        BrainyArchitectureRequest(
            name="LiquidPredictiveCentillion",
            family="predictive_coding_sparse_moe",
            target_params="1e303",
            base_params="4B",
        )
    )
    assert cent["ok"] is True
    assert len(cent["specialists_engaged"]) == 10
    assert cent["scale_plan"]["accounting"]["requires_compositional_virtualization"] is True
    assert "class LiquidPredictiveCentillion(nn.Module):" in cent["pytorch_scaffold"]
    assert cent["training_dispatch"]["vram_cap_fraction"] <= 0.72

    micro = agent.design(
        BrainyArchitectureRequest(
            name="SpikingEdge50M",
            family="spiking_attention_edge_micro",
            target_params="50M",
            base_params="50M",
        )
    )
    assert micro["ok"] is True
    assert micro["scale_plan"]["accounting"]["requires_compositional_virtualization"] is False


def test_brainy_federate_and_voice_cli(capsys: Any) -> None:
    rc_stat = cli_main(["brainy", "status"])
    assert rc_stat == 0
    out_stat = json.loads(capsys.readouterr().out)
    assert out_stat["ok"] is True
    assert out_stat["specialists_total"] == 10

    rc_des = cli_main(
        ["brainy", "design", "--name", "NextGenFlow", "--target-params", "1e303"]
    )
    assert rc_des == 0
    out_des = json.loads(capsys.readouterr().out)
    assert out_des["ok"] is True
    assert "class NextGenFlow(nn.Module):" in out_des["pytorch_scaffold"]

    rc_fed = cli_main(
        ["brainy", "federate", "--name", "NextGenFlow", "--target-params", "1e303"]
    )
    assert rc_fed == 0
    out_fed = json.loads(capsys.readouterr().out)
    assert out_fed["ok"] is True
    assert out_fed["agent_id"] == "brainy-v1"

    rc_voice = cli_main(["brainy", "voice"])
    assert rc_voice == 0
    out_voice = json.loads(capsys.readouterr().out)
    assert out_voice["ok"] is True
    assert out_voice["voice"]["text_in_hot_path"] is False
    assert out_voice["voice"]["sample_rate_hz"] == 24000

