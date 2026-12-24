# BrainBuilder Bidirectional Integration (`organism-brainbuilder-v1`)

Organism (`X:\Projects\Organism`, `Luci/Organism`, `https://github.com/LoopyLuci/organism`) integrates bidirectionally with **BrainBuilder** (`Z:\Projects\BrainBuilder`) via the versioned `organism-brainbuilder-v1` cross-link contract.

## Architecture

- **Organism → BrainBuilder (`sdk/python/organism_sdk/brainbuilder_bridge.py`):**
  - Auto-discovers BrainBuilder via `$BRAINBUILDER_ROOT` or default `Z:\Projects\BrainBuilder`.
  - Reads `organism_brainbuilder_manifest.json` (and `organism_data/brainbuilder_manifest.json` mirror) plus `registry/components.json`.
  - Invokes BrainBuilder's Rust CLI (`brainbuilder.exe`) for `moe`, `heos`, and `surgery` execution plans.
  - Invokes HEOS v1 advisory-only hardware efficiency audits (`scripts/heos_orchestrator.py --live-audit --with-watchdog`).
  - Imports BrainBuilder trained models & MoE/MoA bundles into `organism_data/imported_models/<model_id>.json` with Organism-compatible identity, capability, and safety metadata.
  - Exports Organism evolutionary fitness traces & episodes (`OrganismEpisode`) into `Z:\Projects\BrainBuilder\datasets\organism_exports\<run_id>.jsonl` + `.meta.json`.
- **BrainBuilder → Organism (`Z:\Projects\BrainBuilder\core\src\organism_bridge.rs` & `scripts\organism_bridge.py`):**
  - Auto-discovers Organism via `$ORGANISM_ROOT` or default `X:\Projects\Organism`.
  - Publishes and mirrors `organism_brainbuilder_manifest.json`.
  - Exports Organism-ready model bundles (`brainbuilder organism export-bundle`).
  - Imports Organism episodes with safety-veto filtering, minimum-fitness gating, and deduplication into BrainBuilder SFT JSONL (`brainbuilder organism import-episodes`).

## CLI Usage

```bash
organism brainbuilder status
organism brainbuilder models
organism brainbuilder components
organism brainbuilder plan --kind heos --hardware shivati
organism brainbuilder plan --kind surgery --op compose-moa --experts 4 --top-k 2
organism brainbuilder heos-audit
organism brainbuilder import-model --model-id heos-v1
organism brainbuilder export-episode --task-domain planning --prompt "..." --response "..." --fitness 0.92
```

## Python SDK Usage

```python
from organism_sdk import BrainBuilderBridge, OrganismEpisode

bridge = BrainBuilderBridge()
status = bridge.status()
heos_plan = bridge.plan("heos", hardware="shivati")
bridge.import_model_into_organism("heos-v1")
bridge.export_episodes([
    OrganismEpisode(
        task_domain="stardew_planning",
        prompt="Plan Year 1 Spring crops",
        response="Plant parsnips, buy cauliflower/kale, unlock greenhouse",
        fitness_score=0.94,
        safety_passed=True,
    )
])
```

## See Also

- BrainBuilder counterpart doc: `Z:\Projects\BrainBuilder\docs\ORGANISM_INTEGRATION.md`
- Tests: `sdk/python/tests/test_brainbuilder_bridge.py`
