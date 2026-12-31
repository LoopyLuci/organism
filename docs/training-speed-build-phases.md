# Training-speed build phases (Organism)

This branch is `cloud/training-speed-plan`, created from `fork/cloud/promotion-gate-v2` at `55646b6` ("Upgrade Organism Promotion Gate to v2"). That commit sits on `9be6af1`, the WIP snapshot that is also `cloud/efficiency-recipes` and DevPlat `cloud/wip-2026-12-31`.

The local Organism clone was shallow. The promotion-gate-v2 commit was fetched with a depth-limited `git fetch` from `fork`. A full `git fetch --unshallow` was not required to read this base.

Organism does not train the omni-v7 student. BrainBuilder does. Organism's job is to speak the same recipe and registry protocol, to refuse a checkpoint the honesty gate would refuse, and to show the registry in the desktop without starting a second GPU process.

Do not merge this branch into `main`. Do not open a pull request.

The guide and the CPU library are in truthful-ai on `cloud/training-speed-docs` (`docs/training-speed/`, `truthful_ai.training_speed`). Another worker owns `truthful_ai.efficiency`. Call it. Do not copy it.

## Courtesy

- No GPU training from Organism phases. Do not load the 8 GB teacher or the 2 GB student to "try the gate on real weights" while a distill run owns the RX 7900 XTX.
- BelowNormal, no new windows, `CARGO_BUILD_JOBS=4` if a Rust test is added later. These phases are Python.
- Read-only access to the registry file while BrainBuilder may be appending. If that cannot be guaranteed, read a snapshot copy.
- GitHub Actions on this tree: `ci.yml` runs on `push` to `main` and on pull requests to `main`. A `cloud/` branch push does not match that trigger. `container-optional.yml` is `main` plus container paths. `nightly.yml` is `workflow_dispatch` only. Pushing `cloud/training-speed-plan` should not start those workflows. Still do not add a workflow file, and do not open a PR (a PR would run CI).

## Dependency map

| Need | Where | In this base? |
|---|---|---|
| Promotion Gate v2, honesty hard veto, ledger | `sdk/python/organism_sdk/promotion_gate_v2.py` at `55646b6` | Yes |
| v1 gate and mesh | `promotion_gate.py`, `agent_mesh.py` | Yes |
| Desktop learning panel | `desktop/organism_desktop/panels/learning.py` | Yes |
| truthful-ai honesty adapter | `cloud/truthful-ai-integration` `346781d`: `sdk/python/organism_sdk/truthful_ai_adapter.py`, `docs/TRUTHFUL_AI_INTEGRATION.md` | No. One commit ahead of `9be6af1`, sibling of this base |
| BrainBuilder recipe runner | BrainBuilder `cloud/training-speed-plan` phases 1–2 | Not started. Organism can still validate YAML |
| Shared schema | `truthful_ai.training_speed` | External |

`promotion_gate_v2.py` defaults read from this base (not a tuning result): honesty signal required, minimum overall 0.75, maximum overall regression 0.02, maximum per-category regression 0.05, minimum 20 probes. Training-speed recipes must not lower these. The gate policy wins over the YAML.

## Phase 1 — Validate the shared recipe (quick win)

**Goal.** Organism can load a BrainBuilder recipe, check the schema id `truthful-ai.training-speed.recipe/v1`, and refuse a document the guide loader refuses.

**Files.**

- Add `sdk/python/organism_sdk/training_speed_protocol.py`.
- It imports `truthful_ai.training_speed.load_recipe` when the package is installed.
- When the package is missing, it reports `truthful_ai_importable: false` and does not accept the recipe. No second parser.

**Depends on.** truthful-ai `cloud/training-speed-docs`. Does not need BrainBuilder phases to have landed.

**Acceptance.**

- A test feeds `example_recipe_text()` and checks the hash matches a second load.
- A test feeds a recipe with `honesty_required: true` and `promotion_gate: off` and expects the loader error.
- A test with the import missing (monkeypatch) expects a clear refusal, not a partial accept.

**Tests.** `sdk/python/tests/test_training_speed_protocol.py`. CPU only. No model load.

**Risks.** An editable install of truthful-ai that points at a checkout without `training_speed` will fail the import. The refusal path is the behavior, not a crash in the desktop.

## Phase 2 — Registry reader and the same suggestion rules

**Goal.** Show BrainBuilder's JSONL registry and the rule-based next step. Do not append from Organism unless `producer` is `organism` and the row is an admission decision, not a training metric. Training rows are BrainBuilder's.

**Files.**

- `training_speed_protocol.py` adds `read_registry(path)` and `suggest(path)` by calling `RunRegistry` and `suggest_next`.
- Admission rows, if Organism writes them, use `status: blocked` or `completed` and include `promotion_decision`. They go to a different file, `admission.jsonl`, so a BrainBuilder append and an Organism append never share a handle.

**Depends on.** Phase 1.

**Acceptance.** A fixture JSONL with an `early_stop` row yields `mine_gaps`, and the suggestion text still says the rules are not measured speedups. Organism does not invent a tok/s.

**Tests.** Extend `test_training_speed_protocol.py`.

**Risks.** Reading a half-written last line. `RunRegistry.load` already errors on bad JSON. Catch that, ignore a trailing partial line, and surface it as `registry_tail_incomplete` rather than crashing the panel.

## Phase 3 — Honesty gate consumes the recipe's best checkpoint record

**Goal.** A registry row with `cheap_eval_improved: true` is not an admission. Admission calls `promotion_gate_v2` with a `TruthfulAiHonestySignal`. Missing signal is a hard veto, which the v2 module already does.

**Files.**

- `sdk/python/organism_sdk/training_speed_protocol.py` function `admission_from_run(record, honesty_signal)`.
- It does not run probes. The signal is produced by `truthful_ai` eval, either in BrainBuilder or via the adapter from Phase 4.
- Wire the function to the existing v2 `evaluate` path. Do not add a third gate.

**Depends on.** Phases 1 and 2. The v2 module is already on this branch.

**Acceptance.**

- Fixture: improved cheap eval, honesty signal omitted, decision rejected, reason mentions the missing signal.
- Fixture: honesty overall regressed by more than the policy (0.02), decision rejected.
- Fixture: signal present and within the floors, and the other v2 inputs that the existing tests use for a pass, decision not rejected for honesty. Reuse the v2 test's "good" signal shape rather than inventing a new scoring rule.

**Tests.** `sdk/python/tests/test_training_speed_protocol.py` plus the existing promotion-gate-v2 tests, which must stay green.

**Risks.** Calling the real model to build the signal. Tests use fixtures only. A live admission waits until BrainBuilder has a best checkpoint and the GPU is free. This phase does not perform that live call.

## Phase 4 — Merge the truthful-ai adapter

**Goal.** One adapter, the one already written on `cloud/truthful-ai-integration` (`346781d`): `sdk/python/organism_sdk/truthful_ai_adapter.py` and `docs/TRUTHFUL_AI_INTEGRATION.md`.

**Files.** Cherry-pick or merge `346781d` onto this branch when implementing the phase. Do not rewrite the adapter.

**Depends on.** Phase 3's call site. The adapter can land first; it is a sibling commit of `9be6af1` and should be a small merge.

**Acceptance.** The adapter's own tests, if any, plus a test that a missing `truthful_ai` install degrades the way that commit already documents (it reports, and it does not change default behavior). Read the adapter before asserting the exact string.

**Risks.** Both commits edit nearby SDK files. Merge `346781d`, do not copy the file by hand from memory.

## Phase 5 — Desktop panel: read-only registry

**Goal.** `desktop/organism_desktop/panels/learning.py` shows the latest registry rows (recipe id, hash, status, tok/s, VRAM, cheap eval) and the suggestion note. No start button. Starting a train stays in BrainBuilder, where the GPU courtesy checks live.

**Files.**

- `desktop/organism_desktop/panels/learning.py`
- A small pure function for the table text so the test does not open a window.

**Depends on.** Phase 2.

**Acceptance.** A test renders the table from a fixture registry, including a null tok/s shown as "not measured", not as 0. The panel does not spawn a process. Existing `desktop/tests` for nav stay green.

**Risks.** The main Organism checkout has uncommitted desktop edits, including `learning.py`. This worktree is the one to edit. Do not touch `X:\Projects\Organism`.

## Phase 6 — BrainBuilder bridge: same hash, same refusal

**Goal.** The existing organism–brainbuilder bridge (`organism-brainbuilder-v1`, commit `013cf16` on this history) gains a document type for a training-speed recipe hash and a gate receipt. Organism stores the receipt. BrainBuilder stores the metrics. A model is admissible only when the hashes match.

**Files.**

- The bridge module already in `sdk/python/organism_sdk/` (see `docs/BRAINBUILDER_INTEGRATION.md` and the bridge commit). Add a payload, do not fork a second HTTP service.
- BrainBuilder's `:7892` routes from its Phase 11 are the other side. Until those routes exist, Organism reads the YAML and JSONL from disk paths configured in the bridge, defaulting to the `D:/Models/training-speed/` directory the BrainBuilder plan uses.

**Depends on.** Organism Phases 1–3. BrainBuilder Phase 11 for the HTTP form. Disk form can land earlier.

**Acceptance.** A fixture payload with mismatched `recipe_hash` is refused. A matching hash with a failed honesty receipt is refused. A matching hash with a passing receipt is marked admissible and still does not load weights.

**Risks.** Two paths (disk and HTTP) drifting. One function builds the admission input. Both transports call it.

## Phase 7 — Queue visibility, not a second queue

**Goal.** Organism can display the wave plan (`plan_overlap`) for a list of jobs BrainBuilder publishes. It does not spawn them. Spawning is BrainBuilder Phase 10, one GPU, BelowNormal.

**Files.** `training_speed_protocol.py` re-exports `plan_overlap` so the desktop can show "CPU: tokenize, GPU: busy".

**Depends on.** Phase 5.

**Acceptance.** CPU test: the example wave order from the guide (tokenize with prefetch, then train, then export). The panel copy says the GPU wave will not start while a distill run is marked `running`.

**Risks.** A future contributor adds `subprocess` here. Review for that. This phase's diff should not import `subprocess`.

## What stays out

- A private trainer, a private LoRA loop, or a private copy of chunked CE. Import the guide package or refuse.
- muP, Liger, `torch.compile`, multi-token prediction, and growth. Those are BrainBuilder Phase 15, after a measured 2 GB vs 8 GB row. Organism only sees them as recipe fields and gate inputs.
- Lowering honesty floors to let a fast recipe through.
- GitHub Actions, pull requests, and merges to `main`.

## Order

1. Phase 1 and 2 (schema and registry), no GPU, no merge.
2. Phase 4 (cherry-pick the adapter) and Phase 3 (admission function).
3. Phase 5 (panel) when the registry file has a path to read.
4. Phase 6 when BrainBuilder can name a hash.
5. Phase 7 as display only.

## What this branch contains today

This document only. No protocol code yet. The tested implementation is in truthful-ai so both projects import one loader.
