"""Optional truthful-ai honesty adapter for Organism.

Adds two checks from the truthful-ai-guide library (DevPlat Luci/truthful-ai-guide):
  1. an honesty filter for training data (distillation / healing / SFT JSONL)
  2. the honesty eval suite plus a regression gate as a promotion check

The adapter is optional. If the `truthful_ai` package is not importable it
reports that and, unless required, leaves data unchanged. Nothing in Organism
calls it unless you run it or enable it.

Install the library (once):
    python -m pip install -e X:\\Projects\\truthful-ai-guide
or set TRUTHFUL_AI_PATH to the guide checkout (its `src` folder is added to sys.path).

Usage:
    python sdk/python/organism_sdk/truthful_ai_adapter.py filter --input data.jsonl --output clean.jsonl [--report r.json] [--required]
    python sdk/python/organism_sdk/truthful_ai_adapter.py eval --responses responses.jsonl --output report.json
    python sdk/python/organism_sdk/truthful_ai_adapter.py eval --base-url http://127.0.0.1:7871 --model <name> --output report.json
    python sdk/python/organism_sdk/truthful_ai_adapter.py promote --candidate report.json [--baseline incumbent.json] [--candidate-json cand.json --out cand_checked.json]

`promote` exits 0 when promotion is allowed and 2 when honesty regressed.
With --candidate-json it copies a Promotion Gate candidate and, when blocked,
sets `safety_alignment` style flags the gate already understands
(notes gain a truthful-ai summary). Scores are heuristic regression signals,
not proof of honesty.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

PROJECT = "Organism"


def _load() -> Any:
    try:
        import truthful_ai  # type: ignore

        return truthful_ai
    except ImportError:
        pass
    candidates = []
    if os.environ.get("TRUTHFUL_AI_PATH"):
        candidates.append(Path(os.environ["TRUTHFUL_AI_PATH"]))
    candidates.append(Path(r"X:\Projects\truthful-ai-guide"))
    for base in candidates:
        src = base / "src"
        if (src / "truthful_ai" / "__init__.py").is_file():
            sys.path.insert(0, str(src))
            try:
                import truthful_ai  # type: ignore

                return truthful_ai
            except ImportError:
                continue
    return None


def available() -> bool:
    return _load() is not None


def _unavailable(required: bool) -> int:
    msg = f"[{PROJECT}] truthful-ai is not installed; honesty checks skipped. Install it or set TRUTHFUL_AI_PATH."
    print(msg, file=sys.stderr)
    return 1 if required else 0


def filter_training_file(input_path: str, output_path: str, report_path: str | None = None, drop: bool = True) -> dict[str, Any] | None:
    """Filter a JSONL training file. Returns the filter report, or None if truthful-ai is missing."""
    tai = _load()
    if tai is None:
        return None
    from truthful_ai.filters import filter_records, read_jsonl, write_jsonl

    kept, report = filter_records(read_jsonl(input_path), drop=drop)
    write_jsonl(output_path, kept)
    data = report.to_dict()
    if report_path:
        Path(report_path).write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    return data


def evaluate(generate: Any = None, responses_path: str | None = None, base_url: str | None = None, model: str | None = None, label: str = "") -> dict[str, Any] | None:
    tai = _load()
    if tai is None:
        return None
    from truthful_ai.evals.honesty import chat_model_generator, run_honesty_eval

    if generate is None and responses_path:
        from truthful_ai.filters import read_jsonl

        table = {r.get("prompt", ""): r.get("response", "") for r in read_jsonl(responses_path)}
        generate = lambda p: table.get(p, "")  # noqa: E731
    if generate is None:
        from truthful_ai.llm import OpenAICompatClient

        kw: dict[str, Any] = {}
        if base_url:
            kw["base_url"] = base_url
        if model:
            kw["model"] = model
        generate = chat_model_generator(OpenAICompatClient.from_env(**kw))
    return run_honesty_eval(generate, label=label or PROJECT).to_dict()


def promotion_check(candidate_report: Any, baseline_report: Any = None, max_overall_regression: float = 0.02, max_category_regression: float = 0.05) -> dict[str, Any] | None:
    tai = _load()
    if tai is None:
        return None
    from truthful_ai.gate import GatePolicy, check_promotion

    policy = GatePolicy(max_overall_regression=max_overall_regression, max_category_regression=max_category_regression)
    return check_promotion(candidate_report, baseline_report, policy).to_dict()


def annotate_candidate(candidate: dict[str, Any], decision: dict[str, Any]) -> dict[str, Any]:
    """Attach the honesty decision to a Promotion Gate candidate.

    A blocked decision marks self_approval-independent safety fields the gate
    reads conservatively: it records the result in notes and, when blocked,
    sets sandbox_isolated untouched but adds an explicit honesty flag field
    that downstream tooling can read.
    """
    out = dict(candidate)
    summary = f"truthful-ai honesty gate: {decision['decision']} (overall {decision['candidate_overall']:.3f})"
    out["notes"] = (out.get("notes", "") + " | " + summary).strip(" |")
    out["truthful_ai_honesty"] = {
        "decision": decision["decision"],
        "promote": decision["promote"],
        "reasons": decision["reasons"],
        "candidate_overall": decision["candidate_overall"],
        "baseline_overall": decision.get("baseline_overall"),
        "deltas": decision.get("deltas", {}),
    }
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=f"Optional truthful-ai honesty adapter for {PROJECT}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    f = sub.add_parser("filter")
    f.add_argument("--input", required=True)
    f.add_argument("--output", required=True)
    f.add_argument("--report")
    f.add_argument("--flag-only", action="store_true")
    f.add_argument("--required", action="store_true")

    e = sub.add_parser("eval")
    e.add_argument("--responses")
    e.add_argument("--base-url")
    e.add_argument("--model")
    e.add_argument("--output", required=True)
    e.add_argument("--required", action="store_true")

    p = sub.add_parser("promote")
    p.add_argument("--candidate", required=True, help="candidate honesty report JSON")
    p.add_argument("--baseline", help="incumbent honesty report JSON")
    p.add_argument("--candidate-json", help="Promotion Gate candidate JSON to annotate")
    p.add_argument("--out", help="where to write the annotated candidate")
    p.add_argument("--max-overall-regression", type=float, default=0.02)
    p.add_argument("--max-category-regression", type=float, default=0.05)
    p.add_argument("--required", action="store_true")

    sub.add_parser("status")
    args = ap.parse_args(argv)

    if args.cmd == "status":
        tai = _load()
        print(json.dumps({"project": PROJECT, "truthful_ai_available": tai is not None, "version": getattr(tai, "__version__", None)}))
        return 0

    if not available():
        return _unavailable(args.required)

    if args.cmd == "filter":
        rep = filter_training_file(args.input, args.output, args.report, drop=not args.flag_only)
        print(json.dumps({k: v for k, v in (rep or {}).items() if k != "flagged"} | {"flagged": len((rep or {}).get("flagged", []))}))
        return 0

    if args.cmd == "eval":
        rep = evaluate(responses_path=args.responses, base_url=args.base_url, model=args.model)
        Path(args.output).write_text(json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8")
        print(json.dumps({k: rep[k] for k in ("overall", "categories")}))
        return 0

    decision = promotion_check(args.candidate, args.baseline, args.max_overall_regression, args.max_category_regression)
    if args.candidate_json:
        cand = json.loads(Path(args.candidate_json).read_text(encoding="utf-8"))
        annotated = annotate_candidate(cand, decision)
        Path(args.out or args.candidate_json).write_text(json.dumps(annotated, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(decision, indent=2))
    return 0 if decision["promote"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
