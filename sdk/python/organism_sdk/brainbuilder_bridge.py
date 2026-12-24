"""Bidirectional Organism <-> BrainBuilder cross-link bridge (organism-brainbuilder-v1).

Auto-discovers a local BrainBuilder checkout (via $BRAINBUILDER_ROOT or default
Z:\\Projects\\BrainBuilder), inspects its component registry, MoE/MoA blueprints,
HEOS hardware optimizer, and trained checkpoints, invokes BrainBuilder CLI/scripts,
imports BrainBuilder models into Organism's runtime registry, and exports Organism
evolutionary fitness traces back into BrainBuilder SFT/RL datasets.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import uuid
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

SCHEMA_VERSION = "organism-brainbuilder-v1"
DEFAULT_BRAINBUILDER_ROOT = Path(r"Z:\Projects\BrainBuilder")
DEFAULT_ORGANISM_ROOT = Path(r"X:\Projects\Organism")
DEFAULT_HEOS_EXPORT_DIR = Path(r"E:\AIModels\HEOS-v1")


def _utc_now_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


@dataclass(frozen=True)
class BrainBuilderPaths:
    """Resolved paths inside a BrainBuilder checkout."""

    root: Path
    exists: bool
    components_registry: Path
    checkpoints_dir: Path
    scripts_dir: Path
    datasets_dir: Path
    episode_export_dir: Path
    manifest_path: Path
    cli_binary: Path | None
    python_executable: Path

    def to_dict(self) -> dict[str, Any]:
        return {
            "root": str(self.root),
            "exists": self.exists,
            "components_registry": str(self.components_registry),
            "components_registry_exists": self.components_registry.is_file(),
            "checkpoints_dir": str(self.checkpoints_dir),
            "scripts_dir": str(self.scripts_dir),
            "datasets_dir": str(self.datasets_dir),
            "episode_export_dir": str(self.episode_export_dir),
            "manifest_path": str(self.manifest_path),
            "manifest_exists": self.manifest_path.is_file(),
            "cli_binary": str(self.cli_binary) if self.cli_binary else None,
            "python_executable": str(self.python_executable),
        }


@dataclass(frozen=True)
class OrganismEpisode:
    """Single evolutionary/runtime episode exported from Organism to BrainBuilder."""

    task_domain: str
    prompt: str
    response: str
    fitness_score: float
    metabolic_cost: float = 0.0
    safety_passed: bool = True
    source_organism: str = "organism-v1.11"
    episode_id: str = field(default_factory=lambda: f"ep-{uuid.uuid4().hex[:12]}")
    tags: tuple[str, ...] = ()
    metadata: dict[str, Any] = field(default_factory=dict)
    timestamp_utc: str = field(default_factory=_utc_now_iso)
    schema_version: str = SCHEMA_VERSION

    def to_record(self) -> dict[str, Any]:
        d = asdict(self)
        d["tags"] = list(self.tags)
        return d

    @classmethod
    def from_mapping(cls, raw: dict[str, Any]) -> OrganismEpisode:
        tags_raw = raw.get("tags", ())
        tags = tuple(str(t) for t in tags_raw) if isinstance(tags_raw, (list, tuple)) else ()
        meta_raw = raw.get("metadata", {})
        metadata = dict(meta_raw) if isinstance(meta_raw, dict) else {}
        return cls(
            task_domain=str(raw["task_domain"]),
            prompt=str(raw["prompt"]),
            response=str(raw["response"]),
            fitness_score=float(raw["fitness_score"]),
            metabolic_cost=float(raw.get("metabolic_cost", 0.0)),
            safety_passed=bool(raw.get("safety_passed", True)),
            source_organism=str(raw.get("source_organism", "organism-v1.11")),
            episode_id=str(raw.get("episode_id") or f"ep-{uuid.uuid4().hex[:12]}"),
            tags=tags,
            metadata=metadata,
            timestamp_utc=str(raw.get("timestamp_utc") or _utc_now_iso()),
            schema_version=str(raw.get("schema_version") or SCHEMA_VERSION),
        )


def _find_cli_binary(root: Path) -> Path | None:
    candidates = [
        root / "target" / "release" / "brainbuilder.exe",
        root / "target" / "debug" / "brainbuilder.exe",
        root / "target" / "release" / "brainbuilder",
        root / "target" / "debug" / "brainbuilder",
    ]
    for cand in candidates:
        if cand.is_file():
            return cand
    return None


def _find_bb_python(root: Path) -> Path:
    candidates = [
        root / ".venv-rocm" / "Scripts" / "python.exe",
        root / ".venv" / "Scripts" / "python.exe",
        root / ".venv" / "bin" / "python",
    ]
    for cand in candidates:
        if cand.is_file():
            return cand
    return Path(sys.executable)


def discover_brainbuilder(root: Path | str | None = None) -> BrainBuilderPaths:
    """Resolve BrainBuilder paths from explicit root, BRAINBUILDER_ROOT, or default."""
    if root is not None:
        resolved = Path(root)
    else:
        env_root = os.environ.get("BRAINBUILDER_ROOT", "").strip()
        resolved = Path(env_root) if env_root else DEFAULT_BRAINBUILDER_ROOT

    return BrainBuilderPaths(
        root=resolved,
        exists=resolved.is_dir(),
        components_registry=resolved / "registry" / "components.json",
        checkpoints_dir=resolved / "checkpoints",
        scripts_dir=resolved / "scripts",
        datasets_dir=resolved / "datasets",
        episode_export_dir=resolved / "datasets" / "organism_exports",
        manifest_path=resolved / "organism_brainbuilder_manifest.json",
        cli_binary=_find_cli_binary(resolved),
        python_executable=_find_bb_python(resolved),
    )


def _default_organism_root() -> Path:
    env_root = os.environ.get("ORGANISM_ROOT", "").strip()
    if env_root:
        return Path(env_root)
    here = Path(__file__).resolve()
    if len(here.parents) >= 4 and (here.parents[3] / "pyproject.toml").is_file():
        return here.parents[3]
    return DEFAULT_ORGANISM_ROOT


class BrainBuilderBridge:
    """Seamless bidirectional bridge from Organism into BrainBuilder."""

    def __init__(
        self,
        brainbuilder_root: Path | str | None = None,
        organism_root: Path | str | None = None,
    ) -> None:
        self.paths = discover_brainbuilder(brainbuilder_root)
        self.organism_root = (
            Path(organism_root) if organism_root is not None else _default_organism_root()
        )

    def read_manifest(self) -> dict[str, Any] | None:
        """Read the cross-link manifest from BrainBuilder or Organism mirror."""
        candidates = [
            self.paths.manifest_path,
            self.organism_root / "organism_data" / "brainbuilder_manifest.json",
        ]
        for path in candidates:
            if path.is_file():
                try:
                    data = json.loads(path.read_text(encoding="utf-8"))
                    if isinstance(data, dict):
                        return data
                except (OSError, json.JSONDecodeError):
                    continue
        return None

    def list_components(self) -> dict[str, Any]:
        """Load BrainBuilder registry/components.json summary."""
        reg_path = self.paths.components_registry
        if not reg_path.is_file():
            return {
                "available": False,
                "path": str(reg_path),
                "component_count": 0,
                "moe_moa_presets": [],
                "model_surgery_ops": [],
            }
        raw = json.loads(reg_path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raw = {}
        categories: dict[str, int] = {}
        total_components = 0
        for key, value in raw.items():
            if isinstance(value, list):
                categories[str(key)] = len(value)
                total_components += len(value)
        moe_presets = raw.get("moe_moa_blueprints", raw.get("moe_moa_presets", []))
        surgery_ops = raw.get("model_surgery_ops", [])
        return {
            "available": True,
            "path": str(reg_path),
            "component_count": total_components,
            "categories": categories,
            "moe_moa_presets": moe_presets if isinstance(moe_presets, list) else [],
            "model_surgery_ops": surgery_ops if isinstance(surgery_ops, list) else [],
        }

    def list_models(self) -> list[dict[str, Any]]:
        """Return BrainBuilder models from manifest, or dynamically discover checkpoints."""
        manifest = self.read_manifest()
        if manifest and isinstance(manifest.get("models"), list) and manifest["models"]:
            return [dict(m) for m in manifest["models"] if isinstance(m, dict)]

        models: list[dict[str, Any]] = []
        chk_dir = self.paths.checkpoints_dir
        if chk_dir.is_dir():
            for entry in sorted(chk_dir.iterdir(), key=lambda p: p.name):
                if entry.is_dir():
                    files = [p.name for p in entry.iterdir() if p.is_file()]
                    is_heos = entry.name.startswith("heos")
                    is_vlm = "vlm" in entry.name.lower()
                    kind = (
                        "moe_moa_ensemble"
                        if is_heos
                        else ("multimodal_vlm" if is_vlm else "checkpoint_bundle")
                    )
                    models.append(
                        {
                            "id": entry.name,
                            "kind": kind,
                            "path": str(entry),
                            "format": "safetensors+pt" if is_heos else "lora_adapter",
                            "files": sorted(files)[:20],
                            "standalone_capable": True,
                            "moa_capable": True,
                            "capabilities": (
                                ["hardware_optimization", "telemetry_routing", "safety_veto"]
                                if is_heos
                                else (
                                    ["vision", "tool_calling", "game_control"]
                                    if is_vlm
                                    else ["general"]
                                )
                            ),
                        }
                    )

        heos_manifest = DEFAULT_HEOS_EXPORT_DIR / "manifest.json"
        if heos_manifest.is_file() and not any(m["id"] == "heos-v1-production" for m in models):
            models.append(
                {
                    "id": "heos-v1-production",
                    "kind": "moe_moa_ensemble",
                    "path": str(DEFAULT_HEOS_EXPORT_DIR),
                    "format": "modelmistress_bundle",
                    "standalone_capable": True,
                    "moa_capable": True,
                    "capabilities": [
                        "hardware_optimization",
                        "watchdog_integration",
                        "advisory_audit",
                    ],
                }
            )
        return models

    def status(self) -> dict[str, Any]:
        """Return full Organism <-> BrainBuilder cross-link status."""
        components = self.list_components()
        models = self.list_models()
        manifest = self.read_manifest()
        heos_script = self.paths.scripts_dir / "heos_orchestrator.py"
        surgeon_script = self.paths.scripts_dir / "model_surgeon.py"
        trainer_script = self.paths.scripts_dir / "moe_moa_trainer.py"
        return {
            "ok": self.paths.exists,
            "schema_version": SCHEMA_VERSION,
            "organism_root": str(self.organism_root),
            "brainbuilder": self.paths.to_dict(),
            "manifest_loaded": manifest is not None,
            "manifest_generated_at": (
                manifest.get("generated_at_utc") if isinstance(manifest, dict) else None
            ),
            "components_summary": {
                "available": components["available"],
                "component_count": components["component_count"],
                "moe_moa_preset_count": len(components["moe_moa_presets"]),
                "model_surgery_op_count": len(components["model_surgery_ops"]),
            },
            "scripts": {
                "heos_orchestrator": heos_script.is_file(),
                "model_surgeon": surgeon_script.is_file(),
                "moe_moa_trainer": trainer_script.is_file(),
            },
            "model_count": len(models),
            "model_ids": [str(m.get("id", "")) for m in models],
        }

    def plan(
        self,
        kind: Literal["moe", "heos", "surgery"],
        *,
        hardware: str = "shivati",
        op: str | None = None,
        experts: int | None = None,
        top_k: int | None = None,
        specialist: str | None = None,
        timeout_s: float = 30.0,
    ) -> dict[str, Any]:
        """Request an execution plan from BrainBuilder Rust CLI."""
        cli = self.paths.cli_binary
        if cli is None or not cli.is_file():
            return {
                "ok": False,
                "schema_version": SCHEMA_VERSION,
                "kind": kind,
                "error": "brainbuilder CLI binary not found (run cargo build --bin brainbuilder)",
                "fallback": {
                    "hardware": hardware,
                    "op": op,
                    "brainbuilder_root": str(self.paths.root),
                },
            }

        cmd: list[str] = [str(cli)]
        if kind == "moe":
            cmd.extend(["moe", "plan", "--hardware", hardware])
        elif kind == "heos":
            cmd.extend(["heos", "plan", "--hardware", hardware])
        elif kind == "surgery":
            cmd.extend(["surgery", "plan"])
            if op:
                cmd.extend(["--op", op])
            if experts is not None:
                cmd.extend(["--experts", str(experts)])
            if top_k is not None:
                cmd.extend(["--top-k", str(top_k)])
            if specialist:
                cmd.extend(["--specialist", specialist])
        else:
            raise ValueError(f"Unsupported plan kind: {kind}")

        proc = subprocess.run(
            cmd,
            cwd=str(self.paths.root),
            capture_output=True,
            text=True,
            timeout=timeout_s,
            check=False,
        )
        if proc.returncode != 0:
            return {
                "ok": False,
                "schema_version": SCHEMA_VERSION,
                "kind": kind,
                "returncode": proc.returncode,
                "stderr": proc.stderr.strip(),
            }

        stdout = proc.stdout.strip()
        try:
            parsed: Any = json.loads(stdout)
        except json.JSONDecodeError:
            parsed = {"raw_output": stdout}

        return {
            "ok": True,
            "schema_version": SCHEMA_VERSION,
            "kind": kind,
            "command": cmd,
            "plan": parsed,
        }

    def run_heos_audit(
        self,
        *,
        with_watchdog: bool = True,
        timeout_s: float = 45.0,
    ) -> dict[str, Any]:
        """Run BrainBuilder HEOS v1 advisory-only hardware efficiency audit."""
        script = self.paths.scripts_dir / "heos_orchestrator.py"
        if not script.is_file():
            return {
                "ok": False,
                "schema_version": SCHEMA_VERSION,
                "error": f"HEOS orchestrator script not found at {script}",
            }

        cmd = [str(self.paths.python_executable), str(script), "--live-audit"]
        if with_watchdog:
            cmd.append("--with-watchdog")

        proc = subprocess.run(
            cmd,
            cwd=str(self.paths.root),
            capture_output=True,
            text=True,
            timeout=timeout_s,
            check=False,
        )
        if proc.returncode != 0:
            return {
                "ok": False,
                "schema_version": SCHEMA_VERSION,
                "returncode": proc.returncode,
                "stderr": proc.stderr.strip(),
            }

        stdout = proc.stdout.strip()
        json_start = stdout.find("{")
        parsed: Any
        if json_start >= 0:
            try:
                parsed = json.loads(stdout[json_start:])
            except json.JSONDecodeError:
                parsed = {"raw_output": stdout}
        else:
            parsed = {"raw_output": stdout}

        return {
            "ok": True,
            "schema_version": SCHEMA_VERSION,
            "advisory_only": True,
            "with_watchdog": with_watchdog,
            "audit": parsed,
        }

    def import_model_into_organism(
        self,
        model_id: str,
        *,
        target_dir: Path | None = None,
    ) -> dict[str, Any]:
        """Import a BrainBuilder model/MoE bundle into Organism model registry."""
        models = self.list_models()
        match = next((m for m in models if str(m.get("id")) == model_id), None)
        if match is None:
            raise KeyError(f"BrainBuilder model '{model_id}' not found")

        out_dir = target_dir or (self.organism_root / "organism_data" / "imported_models")
        out_dir.mkdir(parents=True, exist_ok=True)

        artifact_path = Path(str(match.get("path", "")))
        digest = (
            _sha256_file(artifact_path)
            if artifact_path.is_file()
            else hashlib.sha256(f"{model_id}:{artifact_path}".encode()).hexdigest()
        )

        descriptor = {
            "schema_version": SCHEMA_VERSION,
            "imported_at_utc": _utc_now_iso(),
            "source": "brainbuilder",
            "brainbuilder_root": str(self.paths.root),
            "identity": {
                "module_id": f"brainbuilder.{model_id}",
                "model_id": model_id,
                "kind": match.get("kind", "checkpoint_bundle"),
                "version": "1.0.0",
            },
            "artifact_path": str(artifact_path),
            "artifact_exists": artifact_path.exists(),
            "artifact_digest_sha256": digest,
            "format": match.get("format", "unknown"),
            "standalone_capable": bool(match.get("standalone_capable", True)),
            "moa_capable": bool(match.get("moa_capable", True)),
            "capabilities": list(match.get("capabilities", [])),
            "safety_bounds": match.get(
                "safety_bounds",
                {
                    "advisory_only_default": True,
                    "allow_hardware_mutation": False,
                    "require_safety_gate": True,
                },
            ),
            "organism_integration": {
                "role": "learned_expert",
                "moa_routing_eligible": True,
                "degradation_fallback": "deterministic_stub",
            },
        }

        out_path = out_dir / f"{model_id}.json"
        out_path.write_text(json.dumps(descriptor, indent=2) + "\n", encoding="utf-8")
        return {
            "ok": True,
            "schema_version": SCHEMA_VERSION,
            "descriptor_path": str(out_path),
            "descriptor": descriptor,
        }

    def export_episodes(
        self,
        episodes: Sequence[OrganismEpisode | dict[str, Any]],
        *,
        run_id: str | None = None,
        export_dir: Path | None = None,
    ) -> dict[str, Any]:
        """Export Organism evolutionary fitness episodes into BrainBuilder JSONL format."""
        if not episodes:
            raise ValueError("episodes must be non-empty")

        out_dir = export_dir or self.paths.episode_export_dir
        out_dir.mkdir(parents=True, exist_ok=True)

        ts_slug = datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')
        resolved_run_id = run_id or f"org-run-{ts_slug}-{uuid.uuid4().hex[:6]}"
        jsonl_path = out_dir / f"{resolved_run_id}.jsonl"
        meta_path = out_dir / f"{resolved_run_id}.meta.json"

        records: list[dict[str, Any]] = []
        safe_count = 0
        fitness_sum = 0.0
        for item in episodes:
            ep = item if isinstance(item, OrganismEpisode) else OrganismEpisode.from_mapping(item)
            if not (0.0 <= ep.fitness_score <= 1.0):
                raise ValueError(
                    f"Episode {ep.episode_id} fitness_score {ep.fitness_score} outside [0.0, 1.0]"
                )
            rec = ep.to_record()
            records.append(rec)
            if ep.safety_passed:
                safe_count += 1
            fitness_sum += ep.fitness_score

        with jsonl_path.open("w", encoding="utf-8") as f:
            for rec in records:
                f.write(json.dumps(rec, sort_keys=True) + "\n")

        meta = {
            "schema_version": SCHEMA_VERSION,
            "run_id": resolved_run_id,
            "exported_at_utc": _utc_now_iso(),
            "source_organism_root": str(self.organism_root),
            "target_brainbuilder_root": str(self.paths.root),
            "episode_count": len(records),
            "safety_passed_count": safe_count,
            "mean_fitness": round(fitness_sum / len(records), 6),
            "jsonl_path": str(jsonl_path),
            "jsonl_sha256": _sha256_file(jsonl_path),
        }
        meta_path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
        return {
            "ok": True,
            "schema_version": SCHEMA_VERSION,
            "run_id": resolved_run_id,
            "jsonl_path": str(jsonl_path),
            "meta_path": str(meta_path),
            "episode_count": len(records),
            "safety_passed_count": safe_count,
            "mean_fitness": meta["mean_fitness"],
        }


__all__ = [
    "DEFAULT_BRAINBUILDER_ROOT",
    "DEFAULT_ORGANISM_ROOT",
    "SCHEMA_VERSION",
    "BrainBuilderBridge",
    "BrainBuilderPaths",
    "OrganismEpisode",
    "discover_brainbuilder",
]
