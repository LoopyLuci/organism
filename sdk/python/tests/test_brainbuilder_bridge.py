"""Unit and live cross-link integration tests for organism_sdk.brainbuilder_bridge."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from organism_sdk.brainbuilder_bridge import (
    DEFAULT_BRAINBUILDER_ROOT,
    SCHEMA_VERSION,
    BrainBuilderBridge,
    OrganismEpisode,
    discover_brainbuilder,
)
from organism_sdk.cli import main as cli_main


def _make_fake_brainbuilder(tmp_path: Path) -> Path:
    bb = tmp_path / "BrainBuilder"
    (bb / "registry").mkdir(parents=True)
    (bb / "checkpoints" / "heos-v1").mkdir(parents=True)
    (bb / "checkpoints" / "game-vlm-qwen35-4b-stardew-v3").mkdir(parents=True)
    (bb / "scripts").mkdir(parents=True)
    (bb / "datasets").mkdir(parents=True)

    (bb / "registry" / "components.json").write_text(
        json.dumps(
            {
                "components": [{"id": "c1"}, {"id": "c2"}],
                "moe_moa_presets": [{"id": "heos-v1"}],
                "model_surgery_ops": [{"id": "graft_modality_head"}],
            }
        ),
        encoding="utf-8",
    )
    (bb / "checkpoints" / "heos-v1" / "heos-router.safetensors").write_bytes(b"fake-weights")
    (bb / "checkpoints" / "game-vlm-qwen35-4b-stardew-v3" / "training_metrics.json").write_text(
        "{}", encoding="utf-8"
    )
    return bb


def test_discover_and_status_with_temp_repo(tmp_path: Path) -> None:
    bb = _make_fake_brainbuilder(tmp_path)
    org = tmp_path / "Organism"
    org.mkdir()

    paths = discover_brainbuilder(bb)
    assert paths.exists is True
    assert paths.components_registry.is_file()

    bridge = BrainBuilderBridge(brainbuilder_root=bb, organism_root=org)
    status = bridge.status()
    assert status["ok"] is True
    assert status["schema_version"] == SCHEMA_VERSION
    assert status["components_summary"]["component_count"] == 4
    assert status["components_summary"]["moe_moa_preset_count"] == 1
    assert status["components_summary"]["model_surgery_op_count"] == 1
    assert "heos-v1" in status["model_ids"]
    assert "game-vlm-qwen35-4b-stardew-v3" in status["model_ids"]


def test_import_model_into_organism(tmp_path: Path) -> None:
    bb = _make_fake_brainbuilder(tmp_path)
    org = tmp_path / "Organism"
    org.mkdir()

    bridge = BrainBuilderBridge(brainbuilder_root=bb, organism_root=org)
    result = bridge.import_model_into_organism("heos-v1")
    assert result["ok"] is True
    desc_path = Path(result["descriptor_path"])
    assert desc_path.is_file()
    loaded = json.loads(desc_path.read_text(encoding="utf-8"))
    assert loaded["schema_version"] == SCHEMA_VERSION
    assert loaded["identity"]["module_id"] == "brainbuilder.heos-v1"
    assert loaded["moa_capable"] is True
    assert loaded["safety_bounds"]["advisory_only_default"] is True


def test_export_episodes_and_validation(tmp_path: Path) -> None:
    bb = _make_fake_brainbuilder(tmp_path)
    org = tmp_path / "Organism"
    org.mkdir()

    bridge = BrainBuilderBridge(brainbuilder_root=bb, organism_root=org)
    episodes: list[OrganismEpisode | dict[str, Any]] = [
        OrganismEpisode(
            task_domain="stardew_planning",
            prompt="Plan Day 1 Spring optimal stamina route",
            response="Clear 15 tiles, plant parsnips, water, forage south forest",
            fitness_score=0.92,
            metabolic_cost=0.14,
            safety_passed=True,
            tags=("stardew", "planning"),
        ),
        {
            "task_domain": "hardware_tuning",
            "prompt": "Thermal spike on GPU 92C",
            "response": "Throttle background trainer and pin game on CCD0",
            "fitness_score": 0.88,
            "safety_passed": True,
        },
    ]
    out = bridge.export_episodes(episodes, run_id="test-run-001")
    assert out["ok"] is True
    assert out["episode_count"] == 2
    assert out["safety_passed_count"] == 2
    assert Path(out["jsonl_path"]).is_file()
    assert Path(out["meta_path"]).is_file()

    lines = Path(out["jsonl_path"]).read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 2
    rec0 = json.loads(lines[0])
    assert rec0["schema_version"] == SCHEMA_VERSION
    assert rec0["task_domain"] == "stardew_planning"

    with pytest.raises(ValueError):
        bridge.export_episodes([])

    with pytest.raises(ValueError):
        bridge.export_episodes(
            [
                OrganismEpisode(
                    task_domain="bad",
                    prompt="p",
                    response="r",
                    fitness_score=1.5,
                )
            ]
        )


def test_cli_brainbuilder_status_and_models(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    bb = _make_fake_brainbuilder(tmp_path)
    monkeypatch.setenv("BRAINBUILDER_ROOT", str(bb))

    rc = cli_main(["brainbuilder", "status"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert payload["schema_version"] == SCHEMA_VERSION

    rc2 = cli_main(["brainbuilder", "models"])
    assert rc2 == 0
    models_payload = json.loads(capsys.readouterr().out)
    assert models_payload["ok"] is True
    assert models_payload["count"] >= 2


@pytest.mark.skipif(
    not DEFAULT_BRAINBUILDER_ROOT.is_dir(),
    reason="Live Z:\\Projects\\BrainBuilder checkout not present on this host",
)
def test_live_cross_link_discovery_against_brainbuilder() -> None:
    bridge = BrainBuilderBridge()
    status = bridge.status()
    assert status["ok"] is True
    assert status["components_summary"]["available"] is True
    assert status["components_summary"]["component_count"] > 0
    assert status["scripts"]["heos_orchestrator"] is True
    assert status["scripts"]["model_surgeon"] is True
    assert status["scripts"]["moe_moa_trainer"] is True
    assert any("heos" in mid for mid in status["model_ids"])
