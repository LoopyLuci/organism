"""Optional efficiency-recipe adapter for Organism.

Loads ``truthful_ai.efficiency`` from the installed package, from
``TRUTHFUL_AI_PATH``, or from ``X:\\Projects\\truthful-ai-guide``. Organism
does not call it unless you run this module or import the functions below.

Usage:
    python -m organism_sdk.efficiency_adapter status
    python -m organism_sdk.efficiency_adapter list
    python -m organism_sdk.efficiency_adapter describe <recipe-id>
    python -m organism_sdk.efficiency_adapter run <recipe-id> --params "{...}"
    python -m organism_sdk.efficiency_adapter budget [--params-b 2.94]
    python -m organism_sdk.efficiency_adapter smoke
    python -m organism_sdk.efficiency_adapter honesty-gate --recipe <id> [--candidate report.json] [--baseline report.json]

``post_compression_honesty_gate`` is the hook learning loops should call
after pruning, quantisation, distillation, vocabulary surgery, or growth.
A missing honesty report blocks. The analytical budget planner does not.

Shivati courtesy: sustained GPU compute <= 62 percent (ceiling 65), VRAM
<= 70 percent (ceiling 72), BelowNormal priority, at most 12 CPU threads.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

PROJECT = "Organism"


def _ensure_path() -> None:
    candidates = []
    env = os.environ.get("TRUTHFUL_AI_PATH")
    if env:
        candidates.append(Path(env))
    candidates.append(Path(r"X:\Projects\truthful-ai-guide"))
    for base in candidates:
        src = base / "src" if (base / "src" / "truthful_ai" / "__init__.py").is_file() else base
        if (src / "truthful_ai" / "efficiency" / "__init__.py").is_file():
            entry = str(src)
            if entry not in sys.path:
                sys.path.insert(0, entry)
            return


def _load_efficiency() -> Any:
    try:
        from truthful_ai import efficiency as mod

        return mod
    except ImportError:
        pass
    _ensure_path()
    try:
        from truthful_ai import efficiency as mod

        return mod
    except ImportError:
        return None


def available() -> bool:
    return _load_efficiency() is not None


def get_wizard_recipes() -> list[dict[str, Any]] | None:
    """Same JSON catalog BrainBuilder's wizard renders. None if the package is missing."""
    mod = _load_efficiency()
    if mod is None:
        return None
    return mod.default_registry().export_wizard_catalog()


def run_wizard_recipe(recipe_id: str, params: dict[str, Any] | None = None) -> dict[str, Any] | None:
    mod = _load_efficiency()
    if mod is None:
        return None
    return mod.run_recipe(recipe_id, params)


def plan_budget(
    num_params: int = 2_940_000_000,
    mode: str = "lora",
    quant_format: str = "q4_k_m",
    kv_cache_format: str = "q8_0",
    context_len: int = 8192,
) -> dict[str, Any] | None:
    """Shivati training and inference plan plus the 2 bits/parameter capacity estimate."""
    mod = _load_efficiency()
    if mod is None:
        return None
    from truthful_ai.efficiency.budget import SHIVATI_PROFILE, ResourceBudgetPlanner, estimate_knowledge_capacity_bits

    planner = ResourceBudgetPlanner(SHIVATI_PROFILE)
    return {
        "profile": SHIVATI_PROFILE.to_dict(),
        "knowledge_capacity": estimate_knowledge_capacity_bits(num_params),
        "training": planner.plan_training(num_params=num_params, mode=mode).to_dict(),
        "inference": planner.plan_inference(
            num_params=num_params,
            quant_format=quant_format,
            kv_cache_format=kv_cache_format,
            context_len=context_len,
        ).to_dict(),
    }


def post_compression_honesty_gate(
    recipe_id: str,
    candidate_report: Any = None,
    baseline_report: Any = None,
    max_overall_regression: float = 0.02,
    max_category_regression: float = 0.05,
) -> dict[str, Any] | None:
    """Honesty gate hook for any recipe that changes weights or decoding.

    Returns None only when truthful-ai is not installed. Otherwise a recipe
    that requires a re-check and has no candidate report is blocked.
    """
    mod = _load_efficiency()
    if mod is None:
        return None
    spec = mod.default_registry().get_spec(recipe_id)
    if not spec.requires_honesty_recheck:
        return {
            "project": PROJECT,
            "recipe_id": recipe_id,
            "promote": True,
            "decision": "not_required",
            "reasons": ["recipe does not change weights or decoding"],
            "requires_honesty_recheck": False,
        }
    if candidate_report is None:
        return {
            "project": PROJECT,
            "recipe_id": recipe_id,
            "promote": False,
            "decision": "blocked",
            "reasons": ["honesty eval has not been run after compression or growth"],
            "requires_honesty_recheck": True,
        }
    from truthful_ai.gate import GatePolicy, check_promotion

    policy = GatePolicy(
        max_overall_regression=max_overall_regression,
        max_category_regression=max_category_regression,
    )
    decision = check_promotion(candidate_report, baseline_report, policy).to_dict()
    decision["project"] = PROJECT
    decision["recipe_id"] = recipe_id
    decision["requires_honesty_recheck"] = True
    return decision


def _dump(obj: Any) -> None:
    print(json.dumps(obj, indent=2, ensure_ascii=False, default=str))


def _unavailable(required: bool) -> int:
    print(
        f"[{PROJECT}] truthful_ai.efficiency is not installed. "
        "Install X:\\Projects\\truthful-ai-guide or set TRUTHFUL_AI_PATH.",
        file=sys.stderr,
    )
    return 1 if required else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=f"Optional efficiency recipes for {PROJECT}")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("status", "list", "smoke"):
        p = sub.add_parser(name)
        p.add_argument("--required", action="store_true")

    p = sub.add_parser("describe")
    p.add_argument("recipe_id")
    p.add_argument("--required", action="store_true")

    p = sub.add_parser("run")
    p.add_argument("recipe_id")
    p.add_argument("--params", default="{}")
    p.add_argument("--required", action="store_true")

    p = sub.add_parser("budget")
    p.add_argument("--params-b", type=float, default=2.94)
    p.add_argument("--mode", choices=["lora", "qlora", "full"], default="lora")
    p.add_argument("--quant", default="q4_k_m")
    p.add_argument("--kv-quant", default="q8_0")
    p.add_argument("--ctx", type=int, default=8192)
    p.add_argument("--required", action="store_true")

    p = sub.add_parser("honesty-gate")
    p.add_argument("--recipe", required=True)
    p.add_argument("--candidate")
    p.add_argument("--baseline")
    p.add_argument("--max-overall-regression", type=float, default=0.02)
    p.add_argument("--max-category-regression", type=float, default=0.05)
    p.add_argument("--required", action="store_true")

    args = ap.parse_args(argv)
    mod = _load_efficiency()
    if args.cmd == "status":
        version = None
        if mod is not None:
            import truthful_ai

            version = getattr(truthful_ai, "__version__", None)
        _dump({"project": PROJECT, "efficiency_available": mod is not None, "version": version})
        return 0 if mod is not None or not args.required else 1
    if mod is None:
        return _unavailable(getattr(args, "required", False))

    if args.cmd == "list":
        _dump(get_wizard_recipes())
        return 0
    if args.cmd == "describe":
        _dump(mod.default_registry().get_spec(args.recipe_id).to_dict())
        return 0
    if args.cmd == "run":
        _dump(run_wizard_recipe(args.recipe_id, json.loads(args.params)))
        return 0
    if args.cmd == "budget":
        _dump(
            plan_budget(
                num_params=int(round(args.params_b * 1e9)),
                mode=args.mode,
                quant_format=args.quant,
                kv_cache_format=args.kv_quant,
                context_len=args.ctx,
            )
        )
        return 0
    if args.cmd == "smoke":
        from truthful_ai.efficiency.cli import main as efficiency_main

        return int(efficiency_main(["smoke"]))
    decision = post_compression_honesty_gate(
        args.recipe,
        args.candidate,
        args.baseline,
        args.max_overall_regression,
        args.max_category_regression,
    )
    _dump(decision)
    return 0 if decision and decision.get("promote") else 2


if __name__ == "__main__":
    sys.exit(main())
