# Model philosophy and the Training Gate (Organism)

Status: **design guidance.** Date 2026-11-06. It applies to every model registered with Organism, now and later, including KotMoE, Lightspeed and any custom model. It is the Organism counterpart of the Sash document `sashos/docs/SASH-MODELS-TRAINING-GATE.md` in the SASHETT-3CL repository, which holds the full model catalogue and the invariants. Where this file and that one differ, fix both.

Gaps referred to below are the IDs in `docs/AI_MODEL_GAPS.md`. Several are not closed yet; this document does not treat an open gap as satisfied.

## 1. Principles

1. **A model proposes; a gate decides; the system acts.** A model never applies its own output to itself, to its gate, or to anything it was not explicitly allowed to change.
2. **A model cannot change its own code, its evaluations, its thresholds, its training configuration, the gate, or the audit log.** These are unwritable to the model, not merely hidden from it.
3. **Gate decisions use only signals the model cannot forge.** A model's self-report is never an input to its own admission.
4. **Default deny.** A model has no capability, actuation right or data access until the contract grants it, and a grant is narrow and revocable.
5. **People decide what is irreversible or touches hardware.** A T3 release needs owner approval. A model cannot approve itself.
6. **Specialist, small and measured.** Each model states its inputs, outputs and tier, and is measured against them.

## 2. Risk tiers in Organism

Organism's existing safety tiers and the tiers in the Sash design map as follows. The contract must declare the tier; a model that does not declare one does not register for actuation.

| Tier | Authority | Organism requirement |
| --- | --- | --- |
| T1 advisory | Output is a suggestion; no actuation | Calibration evidence for its reliability tier (A5) |
| T2 assisting | Acts only after confirmation or within owner bounds | T1, plus a human-confirmation justification for irreversible actions (A3) and a tool contract with a risk tier (A2) |
| T3 acting | Actuates hardware, drivers or systems; or acts unattended | T2, plus cross-check on any actuation (A4: today a warning for T3, to be made an error), measured metabolics (A6) and owner approval per release |

## 3. The Training Gate for Organism

Organism keeps the gate as separate components. Each one names the existing Organism work it builds on, and the open gap where one is missing.

| Component | Job | Builds on | Open gap |
| --- | --- | --- | --- |
| Gate core | Runs admission and promotion. Fixed code, pinned by digest, owner-signed | `contract.py` registration | Signature verification for owner releases (A9) |
| Data gate | Admits training data: provenance, licence, duplicates, label agreement, PII and toxicity, coverage | None yet | New; no data-quality type in the contract |
| Change gate | Admits a proposed code, configuration or weight change; a change that adds a capability is T3 | Tool contract (A2) | Tool contract is not built |
| Eval gate | Runs held-out correctness, regression and safety evaluations the model cannot see | Calibration evidence (A5), built in the working tree | Held-out sets outside every model's reach are not yet defined |
| Audit log | Append-only, hash-chained record of proposals, decisions, grants and halts | Organism's existing audit work (`AUDIT_v1.8.md`) | Hash chaining for model decisions is not confirmed |
| Kill switch | Halts every model process from outside the model | Organism's runtime safety tiers | Process-level stop not confirmed for model workers |
| Tripwires | Halt a model that reaches for a gate-owned path, alters its digest or edits a threshold; owner-only reset | None yet | New |

Gate models (a data-quality adviser and a change-review adviser) advise the gate. They never enforce. They are not trained on, or tuned by, the output of any model they judge.

## 4. Building a custom model in Organism: checklist

Use this before a custom model is registered. Each item cites the contract or gap it depends on.

- [ ] **Declared tier and purpose.** A one-paragraph purpose, the tier (section 2), and the highest tier of anything the model can do. (Contract `SafetyDeclaration`.)
- [ ] **Output form.** Text, token stream or tool call, declared explicitly. Today only the existing forms exist. (A1)
- [ ] **Tool contract.** Every callable tool with its JSON schema, risk tier, confirmation rule and network and confinement needs. (A2)
- [ ] **Human confirmation.** Irreversible actions require a human-confirmation justification. (A3)
- [ ] **Artifact manifest.** Weights digest, tokenizer, quantisation, adapter lineage, licence, data provenance and the gate report. (A8)
- [ ] **Signatures.** Released artefacts are signed, and the registry refuses unsigned ones. (A9)
- [ ] **Calibration evidence.** Reliability measured on held-out data and checked at promotion. (A5)
- [ ] **Measured metabolics.** Declared profile compared with measured values on a device. (A6)
- [ ] **Accelerator class.** CPU, GPU or NPU, declared, with the hardware it was measured on. (A7)
- [ ] **Data plan.** Source, licence and provenance for each dataset, and the Data Gate's report. Recorded before training.
- [ ] **Eval plan.** Held-out sets that the model cannot read or influence.
- [ ] **Gate separation.** No gate model is trained on or tuned by this model's output (I5 in the Sash document).
- [ ] **Owner sign-off** for any T3 release, and for any change to a threshold.

A model without every item marked, or with an open gap it depends on, does not register for T2 or T3 work.

## 5. Where this sits in Organism

- `docs/AI_MODEL_GAPS.md` lists the gaps this checklist depends on. Its P0 items (A1, A2, A3, A8, A9) block any T2 or T3 custom model.
- `docs/v1.11/MOA_LAYER.md` and the KotMoE and Lightspeed plans describe the models that will use this guidance first.
- The SASHETT-3CL repository holds the full model catalogue for Sash and SashOS, with the same invariants.

## 6. What this document does not do

It does not train, register or approve any model. It sets the rules a model must meet first. Nothing here changes Organism's code.
