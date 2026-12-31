# Efficiency recipes in Organism

Optional adapter over `truthful_ai.efficiency` from DevPlat `Luci/truthful-ai-guide`. Organism learning loops can ask it for a Shivati budget, the same recipe catalog BrainBuilder's wizard renders, and a post-compression honesty gate.

The adapter is off unless you import it or run the module. If the package is missing, the functions return None and the CLI says so. Pass `--required` to exit 1 instead of 0 in that case. A failed honesty gate exits 2.

```powershell
$env:TRUTHFUL_AI_PATH = "X:\Projects\truthful-ai-guide"   # if the package is not installed
$env:HIP_VISIBLE_DEVICES = ""
$env:CUDA_VISIBLE_DEVICES = ""
$env:PYTHONPATH = "X:\Projects\Organism-efficiency\sdk\python"
python -m organism_sdk.efficiency_adapter status
python -m organism_sdk.efficiency_adapter list
python -m organism_sdk.efficiency_adapter budget --params-b 2.94
python -m organism_sdk.efficiency_adapter honesty-gate --recipe model-growth --candidate after.json --baseline before.json
```

Run that from `sdk\python`, or set `PYTHONPATH` to `sdk\python`.

## Python API

```python
from organism_sdk.efficiency_adapter import (
    get_wizard_recipes,
    plan_budget,
    post_compression_honesty_gate,
    run_wizard_recipe,
)

catalog = get_wizard_recipes()
plan = plan_budget(num_params=2_940_000_000, mode="lora")
result = run_wizard_recipe("on-policy-distill", {"objective": "jsd"})
gate = post_compression_honesty_gate("model-growth", candidate_report=after, baseline_report=before)
```

`post_compression_honesty_gate` is the hook to call after pruning, quantisation, distillation, vocabulary surgery, weight sharing, or growth.

- `resource-budget` returns `decision: "not_required"`.
- Any other catalog recipe with no candidate report returns `promote: false` and `decision: "blocked"`.
- A candidate report is scored with `truthful_ai.gate` (default tolerances 0.02 overall, 0.05 per category).

Do not treat a function-preserving growth splice as an honesty result. Re-check after the splice and again after continued training.

## Wizard catalog

The list is `RecipeRegistry.export_wizard_catalog()`. Each object has `id`, `name`, `category`, `description`, `expected_gain`, `cost`, `risk`, `when_to_use`, `requires_honesty_recheck`, `parameters`, and `hardware_courtesy`. Parameter objects have `name`, `field_type` (`int`, `float`, `str`, `bool`, `choice`), `default`, `description`, and `choices`.

`expected_gain` is a hypothesis for planning. It is not an omni-v7 canonical16 measurement.

Recipe ids: `resource-budget`, `vocab-prune`, `qat-export`, `on-policy-distill`, `weight-sharing`, `model-growth`.

## Shivati courtesy

The budget planner's Shivati profile is a Ryzen 9 5900X (12 cores / 24 threads), 64 GB RAM, and one RX 7900 XTX with 24 GB on ROCm.

- Sustained GPU compute at or below 62 percent (ceiling 65).
- VRAM at or below 70 percent, 16.8 GB (ceiling 72 percent).
- Process priority BelowNormal.
- At most 12 CPU threads for builds and tests.
- Weights and datasets only under `D:\Models\`.
- Leave a running 2 GB distillation on the GPU alone.

`plan_budget()["training"]["within_budget"]` must be true before a job starts.

## Honesty bound

Allen-Zhu & Li (2024), arXiv:2404.05405: about 2 bits of factual knowledge per parameter, including at int8. A 2.94B student holds on the order of 0.73 GB of facts under that rule. Retrieval can serve facts beyond that. It does not store them in the GGUF. No module named ReferenceEngine is in this worktree; the gate still applies to whatever retrieval path you wire.

The full survey, matrix, and omni-v7 gate sequence are in `X:\Projects\truthful-ai-guide\docs\model-efficiency\`.
