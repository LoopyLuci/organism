"""Tests for Organism Distributed Ultra-Scale Orchestrator (scale_engine.py)."""

from __future__ import annotations

import json

import pytest
from organism_sdk import cli
from organism_sdk.scale_engine import (
    SCHEMA_VERSION,
    CompositionalExpertFederation,
    HardwareNode,
    format_scale_int,
    parse_scale_int,
)


def test_parse_and_format_centillion_exact_arbitrary_precision() -> None:
    c1 = parse_scale_int("1e303")
    c2 = parse_scale_int("10^303")
    c3 = parse_scale_int("1 centillion")
    assert c1 == c2 == c3 == 10**303
    assert len(str(c1)) == 304
    assert "centillion" in format_scale_int(c1)

    beyond = c1 * (10**7) + 42
    assert len(str(beyond)) == 311
    assert str(beyond).endswith("42")


def test_shivati_centillion_plan_is_honest_and_respects_vram_cap() -> None:
    fed = CompositionalExpertFederation.for_hardware("shivati")
    plan = fed.plan_scale("1e303", base_params_raw="4B", top_k=2, precision_bits=4)

    assert plan["ok"] is True
    assert plan["schema_version"] == SCHEMA_VERSION
    acc = plan["accounting"]
    mem = plan["memory_budget"]

    assert acc["requires_compositional_virtualization"] is True
    assert int(acc["virtual_compositional_params"]) >= 10**303
    assert len(str(int(acc["physical_stored_params"]))) < 20
    assert mem["usable_vram_budget_gb"] == pytest.approx(17.28, abs=0.05)
    assert mem["within_vram_courtesy_cap"] is True
    assert "omni-v7-4b" in plan["placement_tiers"]["gpu_resident"]


def test_cluster_federation_and_verify_invariants() -> None:
    fed = CompositionalExpertFederation.for_hardware("cluster", extra_nodes=8)
    assert len(fed.nodes) == 9
    assert isinstance(fed.nodes[0], HardwareNode)

    fed_out = fed.federate("1e303")
    assert fed_out["ok"] is True
    assert fed_out["courtesy_vram_guard"] is True
    assert len(fed_out["routing_table"]) >= 4

    ver = fed.verify("1e303")
    assert ver["ok"] is True
    assert all(ver["checks"].values())


def test_cli_scale_subcommands(capsys: pytest.CaptureFixture[str]) -> None:
    for argv in (
        ["scale", "plan", "--target-params", "1e303", "--hardware", "shivati"],
        ["scale", "federate", "--target-params", "1e303"],
        ["scale", "verify", "--target-params", "1e303"],
    ):
        rc = cli.main(argv)
        assert rc == 0
        payload = json.loads(capsys.readouterr().out)
        assert payload["ok"] is True
