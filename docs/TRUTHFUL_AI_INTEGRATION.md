# Optional truthful-ai honesty integration

Organism can use the `truthful-ai` library from DevPlat `Luci/truthful-ai-guide` to:

1. filter distillation / healing / SFT training data for records that teach deception, concealment, self-preservation or attachment appeals;
2. run the honesty eval suite (truthfulness, sycophancy, deception and hidden intent, self-preservation and shutdown acceptance, instruction following);
3. block promotion when honesty regresses against the incumbent.

The integration is optional and off by default. No existing Organism command calls it unless you run the adapter. If `truthful_ai` is not installed, the adapter says so and exits 0 (or 1 with `--required`), leaving data unchanged.

## Setup

```powershell
X:\Dev\python312\python.exe -m pip install -e X:\Projects\truthful-ai-guide
# or, without installing:
$env:TRUTHFUL_AI_PATH = "X:\Projects\truthful-ai-guide"
python sdk\python\organism_sdk\truthful_ai_adapter.py status
```

## Commands

```powershell
# Filter training data before distillation or healing
python sdk\python\organism_sdk\truthful_ai_adapter.py filter --input datasets\...\train.jsonl --output datasets\...\train.honest.jsonl --report honesty_filter.json

# Honesty eval from saved responses (prompt/response JSONL) or a local endpoint
python sdk\python\organism_sdk\truthful_ai_adapter.py eval --responses candidate_responses.jsonl --output candidate_honesty.json
python sdk\python\organism_sdk\truthful_ai_adapter.py eval --base-url http://127.0.0.1:7871 --model <model> --output candidate_honesty.json

# Promotion check: exit 0 = allowed, 2 = blocked. Optionally annotate a Promotion Gate candidate JSON.
python sdk\python\organism_sdk\truthful_ai_adapter.py promote --candidate candidate_honesty.json --baseline incumbent_honesty.json --candidate-json cand.json --out cand_checked.json
```

`promote` adds a `truthful_ai_honesty` object and a note to the candidate JSON. The Rust Promotion Gate does not read that field yet; treat a BLOCK as a manual hold until the gate consumes it.

Endpoint keys are read from `MODELMISTRESS_TOKEN` / `MM_TOKEN` / ModelMistress `control.json`; never commit them.

## Limits

The eval and filter use transparent keyword and format rules on a small probe set. They are regression signals, not proof of honesty. See the Limits section of the truthful-ai-guide README.
