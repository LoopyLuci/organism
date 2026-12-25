"""Organism CLI — serve / status / sandbox / validate-config / generative evolve (v1.10)."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


def _add_config(p: argparse.ArgumentParser) -> None:
    p.add_argument("--config", "-c", default=None, help="Path to deploy YAML/JSON")


def _add_data_root(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "--data-root",
        default=None,
        help="Organism data root (artifacts/organisms). Default: ./organism_data",
    )


def _cmd_validate_config(args: argparse.Namespace) -> int:
    from organism_sdk.deploy.config import load_deploy_config, validate_deploy_config

    cfg = load_deploy_config(args.config)
    issues = validate_deploy_config(cfg)
    out = {"ok": not issues, "issues": issues, "config": cfg.as_dict()}
    print(json.dumps(out, indent=2))
    return 0 if not issues else 1


def _cmd_status(args: argparse.Namespace) -> int:
    from organism_sdk.deploy.config import load_deploy_config, validate_deploy_config
    from organism_sdk.deploy.stack import build_minimal_stack
    from organism_sdk.deploy.status_facts import enrich_cli_status

    cfg = load_deploy_config(args.config)
    issues = validate_deploy_config(cfg)
    if issues and not args.force:
        print(json.dumps({"ok": False, "issues": issues}, indent=2))
        return 1
    stack = build_minimal_stack(cfg)
    print(json.dumps(enrich_cli_status(stack), indent=2))
    return 0


def _cmd_serve(args: argparse.Namespace) -> int:
    from organism_sdk.deploy.config import load_deploy_config, validate_deploy_config
    from organism_sdk.deploy.serve import serve_stack
    from organism_sdk.envstore import apply_to_environ

    apply_to_environ()
    cfg = load_deploy_config(args.config)
    issues = validate_deploy_config(cfg)
    if issues and not args.force:
        print(json.dumps({"ok": False, "issues": issues}, indent=2), file=sys.stderr)
        return 1

    from organism_sdk.work.store import default_store_path

    dry = bool(args.dry_run)
    port = args.port
    result = serve_stack(cfg, dry_run=dry, port=port, work_store=default_store_path())
    server = result.pop("_server", None)
    print(json.dumps({k: v for k, v in result.items()}, indent=2))
    if dry or args.once:
        if server is not None:
            server.shutdown()
        return 0
    if server is None:
        return 0
    try:
        import time

        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        server.shutdown()
        return 0


def _data_root(args: argparse.Namespace) -> Path:
    if args.data_root:
        return Path(args.data_root)
    return Path.cwd() / "organism_data"


def _build_generative(args: argparse.Namespace) -> dict[str, Any]:
    from organism_sdk.deploy.config import default_cpu_only_config, load_deploy_config
    from organism_sdk.deploy.stack import build_minimal_stack
    from organism_sdk.generative import (
        ArtifactStore,
        AssetPipeline,
        CodePipeline,
        DraftReplayLog,
        EvolutionRuntime,
        OrganismStore,
        SkillRegistry,
        resolve_backend,
    )
    from organism_sdk.trace import V02TraceSink

    root = _data_root(args)
    art = ArtifactStore(root / "artifacts")
    replay = DraftReplayLog(root / "artifacts" / "draft_replay.json")
    backend_name = getattr(args, "backend", None)
    pipe = CodePipeline(art, backend=resolve_backend(backend_name), replay_log=replay)
    assets = AssetPipeline(art, assets_root=root / "assets")
    skills = SkillRegistry(art)
    organisms = OrganismStore(root / "organisms")
    organisms.ensure_default()
    cfg = (
        load_deploy_config(args.config)
        if getattr(args, "config", None)
        else default_cpu_only_config()
    )
    stack = build_minimal_stack(cfg)
    stack.trace.attach_v02_sink(V02TraceSink())
    runtime = EvolutionRuntime(
        registry=stack.registry,
        trace=stack.trace,
        modules=stack.modules,
        pulse_on_promote=False,
    )
    return {
        "root": root,
        "art": art,
        "pipe": pipe,
        "assets": assets,
        "skills": skills,
        "organisms": organisms,
        "stack": stack,
        "runtime": runtime,
        "replay": replay,
    }


def _print(obj: Any) -> None:
    print(json.dumps(obj, indent=2, default=str))


def _cmd_evolve_skill(args: argparse.Namespace) -> int:
    g = _build_generative(args)
    deps = tuple(args.depends_on or ())
    skill, bundle = g["skills"].generate_skill(
        args.name,
        intent=args.intent,
        code_pipeline=g["pipe"],
        depends_on=deps,
        backend_name=getattr(args, "backend", None),
        auto_promote=False,
    )
    org = g["organisms"].get_active()
    if org is not None:
        g["organisms"].sync_skills(org.organism_id, g["skills"].list_skills())
        g["organisms"].log(
            org.organism_id,
            "skill_generate",
            f"CLI generated skill {skill.name}",
            payload={"skill_id": skill.skill_id, "bundle_id": bundle.bundle_id},
        )
    _print(
        {
            "ok": bundle.stage.value != "REJECTED",
            "skill": skill.as_dict(),
            "bundle": bundle.as_dict(),
            "organism_id": org.organism_id if org else None,
        }
    )
    return 0


def _cmd_evolve_looks(args: argparse.Namespace) -> int:
    g = _build_generative(args)
    if args.pack:
        result = g["assets"].evolve_pack(args.brief)
    else:
        result = g["assets"].evolve_looks(args.brief, kind=args.kind)
    org = g["organisms"].get_active()
    if org is not None and (result.get("ok") if isinstance(result, dict) else True):
        g["organisms"].sync_appearance(org.organism_id, g["assets"].appearance)
        g["organisms"].log(
            org.organism_id,
            "looks_evolve",
            f"CLI looks evolve pack={bool(args.pack)}",
            payload={"brief": args.brief[:80], "pack": bool(args.pack)},
        )
    _print({"ok": True, "result": result, "organism_id": org.organism_id if org else None})
    return 0


def _cmd_evolve_code(args: argparse.Namespace) -> int:
    g = _build_generative(args)
    bundle = g["pipe"].evolve(args.intent, auto_promote=bool(args.auto_promote))
    org = g["organisms"].get_active()
    if org is not None:
        g["organisms"].add_code_revision(org.organism_id, bundle.as_dict())
        g["organisms"].log(
            org.organism_id,
            "code_evolve",
            f"CLI code evolve {bundle.bundle_id}",
            payload={"bundle_id": bundle.bundle_id, "stage": bundle.stage.value},
        )
    hot = None
    if bundle.may_control:
        hot = g["runtime"].after_promote(bundle, organism_id=org.organism_id if org else "cli")
    _print(
        {
            "ok": True,
            "bundle": bundle.as_dict(),
            "hot_register": hot,
            "organism_id": org.organism_id if org else None,
            "product_limit": "promoted modules stay EXPLORATION / may_actuate=False",
        }
    )
    return 0


def _cmd_promote_skill(args: argparse.Namespace) -> int:
    g = _build_generative(args)
    skill = g["skills"].promote_skill(args.skill_id, code_pipeline=g["pipe"])
    org = g["organisms"].get_active()
    hot = None
    bid = skill.code_bundle_id
    if bid:
        b = g["pipe"].bundles.get(bid)
        if b is not None and b.may_control:
            hot = g["runtime"].after_promote(
                b, skill=skill, organism_id=org.organism_id if org else "cli"
            )
    if org is not None:
        g["organisms"].sync_skills(org.organism_id, g["skills"].list_skills())
    _print({"ok": True, "skill": skill.as_dict(), "hot_register": hot})
    return 0


def _cmd_promote_code(args: argparse.Namespace) -> int:
    g = _build_generative(args)
    bundle = g["pipe"].promote(args.bundle_id)
    org = g["organisms"].get_active()
    hot = g["runtime"].after_promote(bundle, organism_id=org.organism_id if org else "cli")
    _print(
        {
            "ok": True,
            "bundle": bundle.as_dict(),
            "hot_register": hot,
            "product_limit": (
                "hot-register caps at EXPLORATION; may_actuate=False forever "
                "unless separate audited actuation policy"
            ),
        }
    )
    return 0


def _cmd_rollback_code(args: argparse.Namespace) -> int:
    g = _build_generative(args)
    rb = g["pipe"].rollback_last_promote(reason=args.reason)
    org = g["organisms"].get_active()
    result = g["runtime"].after_rollback(
        rb, organism_id=org.organism_id if org else "cli", reason=args.reason
    )
    _print({"ok": True, "bundle": rb.as_dict(), "after_rollback": result})
    return 0


def _cmd_bundle_export(args: argparse.Namespace) -> int:
    from organism_sdk.generative import export_organism_bundle

    g = _build_generative(args)
    org = g["organisms"].get_active()
    if org is None:
        org = g["organisms"].ensure_default()
    path = Path(args.path) if args.path else g["root"] / "bundles" / f"{org.organism_id}.zip"
    path.parent.mkdir(parents=True, exist_ok=True)
    out = export_organism_bundle(
        profile=org,
        skills=g["skills"].list_skills(),
        appearance=g["assets"].appearance,
        asset_pipeline=g["assets"],
        dest=path,
    )
    _print({"ok": True, "result": out})
    return 0


def _cmd_bundle_import(args: argparse.Namespace) -> int:
    from organism_sdk.generative import import_organism_bundle

    g = _build_generative(args)
    path = Path(args.path)
    result = import_organism_bundle(
        path=path,
        organism_store=g["organisms"],
        skill_registry=g["skills"],
        asset_pipeline=g["assets"],
        switch_active=not args.no_activate,
    )
    _print({"ok": True, "result": result if isinstance(result, dict) else {"imported": True}})
    return 0


def _cmd_list_templates(args: argparse.Namespace) -> int:
    from organism_sdk.generative import list_templates

    _print({"ok": True, "templates": list_templates(), "backend_default": "template"})
    return 0


def _cmd_list_organisms(args: argparse.Namespace) -> int:
    g = _build_generative(args)
    _print(
        {
            "ok": True,
            "organisms": g["organisms"].list_summaries(),
            "active": g["organisms"].active_id(),
        }
    )
    return 0


def _cmd_replay_draft(args: argparse.Namespace) -> int:
    g = _build_generative(args)
    entry = g["replay"].replay(args.entry_id)
    _print({"ok": True, "entry": entry.as_dict(), "source": entry.source})
    return 0


def _cmd_list_drafts(args: argparse.Namespace) -> int:
    g = _build_generative(args)
    _print({"ok": True, "entries": g["replay"].list_entries()})
    return 0


def _cmd_sandbox(args: argparse.Namespace) -> int:
    """organism sandbox status|run|self-check"""
    from organism_sdk.sandbox import OrganismSandbox, SandboxPolicy

    sb = OrganismSandbox()
    action = args.sandbox_action
    if action == "status":
        _print({"ok": True, **sb.status().as_dict()})
        return 0
    if action == "self-check":
        result = sb.self_check()
        _print(result.as_dict())
        return 0 if result.ok else 1
    if action == "run":
        argv = list(args.argv or [])
        if argv and argv[0] == "--":
            argv = argv[1:]
        if not argv:
            _print({"ok": False, "error": "sandbox run requires a command after --"})
            return 2
        policy = SandboxPolicy.from_env(label=args.label or "cli_run")
        if args.self_sandbox:
            policy = SandboxPolicy.self_containment()
        if args.timeout is not None:
            policy.timeout_s = float(args.timeout)
        if args.no_namespaces:
            policy.use_namespaces = False
        run_result = sb.run(argv, policy=policy)
        _print({"ok": run_result.ok, **run_result.as_dict()})
        return 0 if run_result.ok else 1
    _print({"ok": False, "error": f"unknown sandbox action: {action}"})
    return 2


def _cmd_work(args: argparse.Namespace) -> int:
    """organism work status|tickets|attention|pause|resume|stop|retry|evaluate|label|adopt|drive|replies|runs|rerun"""
    from organism_sdk.work import operator
    from organism_sdk.work.store import WorkStore, default_store_path

    path = Path(args.store) if args.store else default_store_path()
    action = args.work_action
    if action == "drive":
        return _work_drive(args, path)
    if action == "replies":
        return _work_replies(args, path)
    reads_only = action in ("status", "tickets", "attention", "runs")
    if reads_only and not path.exists():
        _print({"ok": False, "error": f"no work store at {path}"})
        return 1
    stopped: str | None = None
    stopped_pid: int | None = None
    with WorkStore(path, read_only=reads_only) as store:
        if action == "status":
            _print(operator.status(store))
        elif action == "tickets":
            _print(operator.tickets(store))
        elif action == "attention":
            _print(operator.attention(store))
        elif action == "runs":
            try:
                _print(operator.runs(store, args.ticket))
            except KeyError:
                _print({"ok": False, "error": f"no ticket {args.ticket}"})
                return 1
        elif action == "rerun":
            try:
                assignment = operator.rerun(store, args.ticket)
            except KeyError:
                _print({"ok": False, "error": f"no open ticket {args.ticket}"})
                return 1
            except ValueError as error:
                _print({"ok": False, "error": str(error)})
                return 1
            _print({"ok": True, "ticket": args.ticket, "assignment": assignment})
        elif action in ("pause", "resume"):
            (operator.pause if action == "pause" else operator.resume)(store)
            _print({"ok": True, "paused": action == "pause"})
        elif action == "stop":
            try:
                stopped_pid = operator.stop(store, args.ticket)
            except KeyError:
                _print({"ok": False, "error": f"no open ticket {args.ticket}"})
                return 1
            stopped = args.ticket
        elif action == "retry":
            _print({"ok": True, "made_due": operator.retry(store, args.kind)})
        elif action == "label":
            from organism_sdk.work.domain import Verdict

            try:
                operator.label(store, args.decision, Verdict(args.verdict))
            except KeyError:
                _print({"ok": False, "error": f"no decision {args.decision}"})
                return 1
            _print({"ok": True, "decision": args.decision, "verdict": args.verdict})
        elif action == "adopt":
            from organism_sdk.signing import load_trust_store
            from organism_sdk.work import codec
            from organism_sdk.work.governance import PolicyRejected
            from organism_sdk.work.policy import Policy

            policy = codec.from_text(Policy, Path(args.policy_file).read_text(encoding="utf-8"))
            signature = bytes.fromhex(Path(args.signature).read_text(encoding="utf-8").strip())
            trust = load_trust_store(Path(args.trust))
            try:
                notified = operator.adopt(store, policy, signature=signature, trust=trust)
            except PolicyRejected as error:
                _print({"ok": False, "error": str(error)})
                return 1
            _print({"ok": True, "policy": policy.version, "notified": notified})
        else:
            from organism_sdk.deploy.config import load_deploy_config

            listen = load_deploy_config(args.config).work.listen
            allowed = None if listen is None else set(listen)
            listens = None if allowed is None else (lambda source, row: (source, row) in allowed)
            try:
                report = operator.evaluate_triggers(store, row=args.row, listens=listens)
            except operator.NoActivePolicy as error:
                _print({"ok": False, "error": str(error)})
                return 1
            _print(
                {
                    "ok": True,
                    "decided": report.decided,
                    "unavailable": report.unavailable,
                    "skipped": report.skipped,
                }
            )
    if stopped is not None:
        # After the store is closed: ending a run's process group can take a few seconds.
        from organism_sdk.work.executors import end_process_group

        ended = stopped_pid is not None and end_process_group(stopped_pid)
        _print({"ok": True, "stopped": stopped, "process_ended": ended})
    return 0


def _work_drive(args: argparse.Namespace, path: Path) -> int:
    """Open Tickets for accepted Decisions and run them, through the executor file's settings."""
    from dataclasses import asdict

    from organism_sdk.deploy.config import load_deploy_config
    from organism_sdk.work import driver
    from organism_sdk.work.executors import executor_from_settings, load_executor
    from organism_sdk.work.store import WorkStore

    try:
        if args.executor:
            executor = load_executor(Path(args.executor))
        else:
            settings = load_deploy_config(args.config).work.executor
            if settings is None:
                raise ValueError(
                    "no executor is configured: pass --executor, or set work.executor in the "
                    "deploy config"
                )
            executor = executor_from_settings(settings)
    except (OSError, ValueError) as error:  # a DeployConfigError is a ValueError
        _print({"ok": False, "error": str(error)})
        return 1
    report = driver.drive(lambda: WorkStore(path), executor, limit=args.limit)
    if report.halted is not None:
        _print({"ok": False, "error": report.halted})
        return 1
    _print({"ok": True, **asdict(report)})
    return 0


def _work_replies(args: argparse.Namespace, path: Path) -> int:
    """Post the queued GitHub replies, or record them as a dry run, as `work.external_writes` sets.

    Off, the default, posts nothing and leaves the replies queued. A dry run records each reply as
    the one it would have posted, so a person can read them before the mode is changed to on.
    """
    from organism_sdk.deploy.config import load_deploy_config
    from organism_sdk.work.channels.github import GitHubChannel
    from organism_sdk.work.channels.replies import reply_handlers
    from organism_sdk.work.store import WorkStore

    try:
        mode = load_deploy_config(args.config).work.external_writes.get("github", "off")
    except (OSError, ValueError) as error:  # a DeployConfigError is a ValueError
        _print({"ok": False, "error": str(error)})
        return 1
    if not path.exists():
        _print({"ok": False, "error": f"no work store at {path}"})
        return 1
    with WorkStore(path) as store:
        handlers = reply_handlers(
            store, GitHubChannel(), enabled=mode == "on", dry_run=mode == "dry_run"
        )
        report = store.run_due(handlers, limit=args.limit)
        would_post = [
            {"receipt": r.id, "conversation": r.conversation, "text": r.text}
            for r in store.dry_run_receipts()
        ]
    _print(
        {
            "ok": True,
            "mode": mode,
            "completed": report.completed,
            "failed": report.failed,
            "would_post": would_post,
        }
    )
    return 0



def _cmd_brainbuilder(args: argparse.Namespace) -> int:
    from organism_sdk.brainbuilder_bridge import BrainBuilderBridge, OrganismEpisode

    bridge = BrainBuilderBridge(brainbuilder_root=getattr(args, "brainbuilder_root", None))
    action = str(args.bb_command)
    if action == "status":
        out = bridge.status()
        _print(out)
        return 0 if out.get("ok") else 1
    if action == "models":
        models = bridge.list_models()
        _print({"ok": True, "count": len(models), "models": models})
        return 0
    if action == "components":
        _print({"ok": True, **bridge.list_components()})
        return 0
    if action == "plan":
        out = bridge.plan(
            args.kind,
            hardware=args.hardware,
            op=args.op,
            experts=args.experts,
            top_k=args.top_k,
            specialist=args.specialist,
        )
        _print(out)
        return 0 if out.get("ok") else 1
    if action == "heos-audit":
        out = bridge.run_heos_audit(with_watchdog=not bool(args.no_watchdog))
        _print(out)
        return 0 if out.get("ok") else 1
    if action == "import-model":
        out = bridge.import_model_into_organism(args.model_id)
        _print(out)
        return 0 if out.get("ok") else 1
    if action == "export-episode":
        ep = OrganismEpisode(
            task_domain=args.task_domain,
            prompt=args.prompt,
            response=args.response,
            fitness_score=float(args.fitness),
            safety_passed=not bool(args.unsafe),
            tags=tuple(args.tags or ()),
        )
        out = bridge.export_episodes([ep], run_id=args.run_id)
        _print(out)
        return 0 if out.get("ok") else 1
    _print({"ok": False, "error": f"unknown brainbuilder subcommand: {action}"})
    return 2






def _cmd_gate(args: argparse.Namespace) -> int:
    from organism_sdk.promotion_gate import OrganismPromotionGate, PromotionCandidate

    gate = OrganismPromotionGate(
        bundle_dir=getattr(args, "bundle_dir", None),
        ledger_path=getattr(args, "ledger", None),
    )
    action = str(args.gate_command)
    if action == "status":
        _print(gate.status())
        return 0
    if action == "verify":
        res = gate.verify()
        _print(res)
        return 0 if res.get("ok") else 1
    if action == "evaluate":
        cand_file = Path(str(args.candidate))
        cand_data = json.loads(cand_file.read_text(encoding="utf-8"))
        cand = PromotionCandidate.from_dict(cand_data)
        inc: PromotionCandidate | None = None
        if getattr(args, "incumbent", None):
            inc_data = json.loads(Path(str(args.incumbent)).read_text(encoding="utf-8"))
            inc = PromotionCandidate.from_dict(inc_data)
        rec = gate.evaluate(cand, inc, record_to_ledger=bool(getattr(args, "record", False)))
        _print(rec)
        return 0 if rec["decision"] == "PROMOTED" else 1
    _print({"ok": False, "error": f"unknown gate subcommand: {action}"})
    return 2


def _cmd_mesh(args: argparse.Namespace) -> int:
    from organism_sdk.agent_mesh import UnifiedAgentMesh

    mesh = UnifiedAgentMesh()
    action = str(args.mesh_command)
    if action == "status":
        _print(mesh.status())
        return 0
    if action == "verify":
        res = mesh.verify()
        _print(res)
        return 0 if res.get("ok") else 1
    if action == "route":
        res = mesh.route(
            str(args.source),
            str(args.target),
            source_modality=str(getattr(args, "source_modality", "text")),
            target_modality=str(getattr(args, "target_modality", "text")),
        )
        _print(res)
        return 0
    _print({"ok": False, "error": f"unknown mesh subcommand: {action}"})
    return 2


def _cmd_brainy(args: argparse.Namespace) -> int:
    from organism_sdk.brainy_agent import BrainyArchitectureRequest, OrganismBrainyAgent

    agent = OrganismBrainyAgent(
        meta_dir=getattr(args, "meta_dir", None),
        brainbuilder_root=getattr(args, "brainbuilder_root", None),
        hardware=str(getattr(args, "hardware", "shivati")),
        extra_nodes=int(getattr(args, "extra_nodes", 0)),
    )
    action = str(args.brainy_command)
    if action == "status":
        _print(agent.status())
        return 0
    if action == "design":
        req = BrainyArchitectureRequest(
            name=str(getattr(args, "name", "BrainyNextGenHybrid")),
            family=str(getattr(args, "family", "hybrid_mamba_transformer")),
            target_params=str(getattr(args, "target_params", "4B")),
            base_params=str(getattr(args, "base_params", "4B")),
            hardware=str(getattr(args, "hardware", "shivati")),
            precision_bits=int(getattr(args, "precision_bits", 4)),
            top_k=int(getattr(args, "top_k", 2)),
        )
        _print(agent.design(req))
        return 0
    if action == "federate":
        _print(
            agent.federate_architecture(
                name=str(getattr(args, "name", "BrainyNextGenHybrid")),
                target_params=str(getattr(args, "target_params", "1e303")),
                top_k=int(getattr(args, "top_k", 2)),
            )
        )
        return 0
    if action == "voice":
        _print(agent.voice_session())
        return 0
    _print({"ok": False, "error": f"unknown brainy subcommand: {action}"})
    return 2


def _cmd_scale(args: argparse.Namespace) -> int:
    from organism_sdk.scale_engine import CompositionalExpertFederation

    fed = CompositionalExpertFederation.for_hardware(
        hardware=str(getattr(args, "hardware", "shivati")),
        extra_nodes=int(getattr(args, "extra_nodes", 0)),
    )
    action = str(args.scale_command)
    target = str(getattr(args, "target_params", "1e303"))
    if action == "plan":
        out = fed.plan_scale(
            target,
            base_params_raw=str(getattr(args, "base_params", "4B")),
            top_k=int(getattr(args, "top_k", 2)),
            precision_bits=int(getattr(args, "precision_bits", 4)),
        )
        _print(out)
        return 0 if out.get("ok") else 1
    if action == "federate":
        out = fed.federate(target, top_k=int(getattr(args, "top_k", 2)))
        _print(out)
        return 0 if out.get("ok") else 1
    if action == "verify":
        out = fed.verify(target)
        _print(out)
        return 0 if out.get("ok") else 1
    _print({"ok": False, "error": f"Unknown scale action: {action}"})
    return 2


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="organism", description="Organism substrate CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_val = sub.add_parser("validate-config", help="Validate deploy profile")
    _add_config(p_val)
    p_val.set_defaults(func=_cmd_validate_config)

    p_stat = sub.add_parser("status", help="Build minimal stack and print status JSON")
    _add_config(p_stat)
    p_stat.add_argument("--force", action="store_true")
    p_stat.set_defaults(func=_cmd_status)

    p_serve = sub.add_parser("serve", help="Serve health/status HTTP for minimal stack")
    _add_config(p_serve)
    p_serve.add_argument("--dry-run", action="store_true", help="Build stack; do not bind")
    p_serve.add_argument("--once", action="store_true", help="Bind briefly then exit (tests)")
    p_serve.add_argument(
        "--port", type=int, default=None, help="Override health port (0=ephemeral)"
    )
    p_serve.add_argument("--force", action="store_true")
    p_serve.set_defaults(func=_cmd_serve)

    # --- Generative evolution (Desktop Evolution parity) ---
    p_es = sub.add_parser("evolve-skill", help="Evolve an Organism skill draft")
    _add_config(p_es)
    _add_data_root(p_es)
    p_es.add_argument("--name", required=True)
    p_es.add_argument("--intent", required=True)
    p_es.add_argument("--depends-on", nargs="*", default=[])
    p_es.add_argument("--backend", default=None, help="template|llm_stub|hosted_llm")
    p_es.set_defaults(func=_cmd_evolve_skill)

    p_el = sub.add_parser("evolve-looks", help="Evolve Organism looks (avatar/theme/pack)")
    _add_config(p_el)
    _add_data_root(p_el)
    p_el.add_argument("--brief", required=True)
    p_el.add_argument("--kind", default="avatar", choices=["avatar", "skin", "icon", "theme"])
    p_el.add_argument("--pack", action="store_true", help="Evolve multi-asset pack")
    p_el.set_defaults(func=_cmd_evolve_looks)

    p_ec = sub.add_parser("evolve-code", help="Evolve generative code bundle")
    _add_config(p_ec)
    _add_data_root(p_ec)
    p_ec.add_argument("--intent", required=True)
    p_ec.add_argument("--auto-promote", action="store_true")
    p_ec.add_argument("--backend", default=None)
    p_ec.set_defaults(func=_cmd_evolve_code)

    p_ps = sub.add_parser("promote-skill", help="Promote a skill through gates")
    _add_config(p_ps)
    _add_data_root(p_ps)
    p_ps.add_argument("--skill-id", required=True)
    p_ps.add_argument("--backend", default=None)
    p_ps.set_defaults(func=_cmd_promote_skill)

    p_pc = sub.add_parser("promote-code", help="Promote a code bundle through gates")
    _add_config(p_pc)
    _add_data_root(p_pc)
    p_pc.add_argument("--bundle-id", required=True)
    p_pc.add_argument("--backend", default=None)
    p_pc.set_defaults(func=_cmd_promote_code)

    p_rb = sub.add_parser("rollback-code", help="Rollback last code promote + deregister")
    _add_config(p_rb)
    _add_data_root(p_rb)
    p_rb.add_argument("--reason", default="cli_rollback")
    p_rb.add_argument("--backend", default=None)
    p_rb.set_defaults(func=_cmd_rollback_code)

    p_be = sub.add_parser("bundle-export", help="Export active Organism bundle zip")
    _add_config(p_be)
    _add_data_root(p_be)
    p_be.add_argument("--path", default=None)
    p_be.set_defaults(func=_cmd_bundle_export)

    p_bi = sub.add_parser("bundle-import", help="Import Organism bundle zip")
    _add_config(p_bi)
    _add_data_root(p_bi)
    p_bi.add_argument("--path", required=True)
    p_bi.add_argument("--no-activate", action="store_true")
    p_bi.set_defaults(func=_cmd_bundle_import)

    p_lt = sub.add_parser("list-templates", help="List generative template library")
    p_lt.set_defaults(func=_cmd_list_templates)

    p_lo = sub.add_parser("list-organisms", help="List Organism profiles")
    _add_config(p_lo)
    _add_data_root(p_lo)
    p_lo.set_defaults(func=_cmd_list_organisms)

    p_ld = sub.add_parser("list-drafts", help="List draft replay log entries")
    _add_config(p_ld)
    _add_data_root(p_ld)
    p_ld.set_defaults(func=_cmd_list_drafts)

    p_rd = sub.add_parser("replay-draft", help="Replay a draft by entry id")
    _add_config(p_rd)
    _add_data_root(p_rd)
    p_rd.add_argument("--entry-id", required=True)
    p_rd.set_defaults(func=_cmd_replay_draft)

    # --- Native sandbox (v1.10) ---
    p_sb = sub.add_parser("sandbox", help="Native Organism sandbox (status|run|self-check)")
    sb_sub = p_sb.add_subparsers(dest="sandbox_action", required=True)
    p_sbs = sb_sub.add_parser("status", help="Sandbox capabilities + policy")
    p_sbs.set_defaults(func=_cmd_sandbox)
    p_sbc = sb_sub.add_parser("self-check", help="Spawn/refuse/timeout self-check")
    p_sbc.set_defaults(func=_cmd_sandbox)
    p_sbr = sb_sub.add_parser("run", help="Run argv inside the native jail")
    p_sbr.add_argument("argv", nargs=argparse.REMAINDER, help="Command after -- ")
    p_sbr.add_argument("--label", default="cli_run")
    p_sbr.add_argument("--timeout", type=float, default=None)
    p_sbr.add_argument("--self-sandbox", action="store_true")
    p_sbr.add_argument("--no-namespaces", action="store_true")
    p_sbr.set_defaults(func=_cmd_sandbox)

    # --- Work agent (v1.12) ---
    store_option = argparse.ArgumentParser(add_help=False)
    store_option.add_argument(
        "--store",
        default=None,
        help="Work store file (default: $ORGANISM_WORK_STORE, else .organism/work/work.sqlite)",
    )
    p_work = sub.add_parser("work", help="Work agent: status, tickets, attention, pause, stop, ...")
    work_sub = p_work.add_subparsers(dest="work_action", required=True)
    for action, text in (
        ("status", "Counts and state, as JSON"),
        ("tickets", "Open Tickets, with their stages"),
        ("attention", "What needs a person"),
        ("pause", "Pause processing; intake keeps recording"),
        ("resume", "Resume processing"),
    ):
        work_sub.add_parser(action, parents=[store_option], help=text).set_defaults(func=_cmd_work)
    p_wstop = work_sub.add_parser(
        "stop", parents=[store_option], help="End a Ticket and drop its waiting replies"
    )
    p_wstop.add_argument("ticket")
    p_wstop.set_defaults(func=_cmd_work)
    p_wretry = work_sub.add_parser(
        "retry", parents=[store_option], help="Make waiting or failing effects due now"
    )
    p_wretry.add_argument("--kind", default=None)
    p_wretry.set_defaults(func=_cmd_work)
    p_weval = work_sub.add_parser(
        "evaluate", parents=[store_option], help="Decide undecided Triggers under the Policy"
    )
    p_weval.add_argument("--row", default="repo", help="The admission row the Triggers arrived in")
    p_weval.add_argument(
        "--config",
        "-c",
        default=None,
        help="Deploy config with work.listen (default: $ORGANISM_CONFIG)",
    )
    p_weval.set_defaults(func=_cmd_work)
    p_wlabel = work_sub.add_parser(
        "label", parents=[store_option], help="Record a verdict on a Decision: agree or disagree"
    )
    p_wlabel.add_argument("decision")
    p_wlabel.add_argument("verdict", choices=["agree", "disagree"])
    p_wlabel.set_defaults(func=_cmd_work)
    p_wadopt = work_sub.add_parser(
        "adopt", parents=[store_option], help="Adopt a Policy that an approver has signed"
    )
    p_wadopt.add_argument("policy_file", help="The Policy, as JSON")
    p_wadopt.add_argument(
        "--signature", required=True, help="File with the approver's signature, hex"
    )
    p_wadopt.add_argument(
        "--trust", required=True, help="Trust store file: approver and author public keys, hex"
    )
    p_wadopt.set_defaults(func=_cmd_work)
    p_wdrive = work_sub.add_parser(
        "drive",
        parents=[store_option],
        help="Open Tickets for accepted Decisions and run them through the executor",
    )
    p_wdrive.add_argument(
        "--executor",
        default=None,
        help="Executor settings, as JSON: root, argv, prepare, slots. "
        "Default: work.executor in the deploy config",
    )
    p_wdrive.add_argument(
        "--config", "-c", default=None, help="Deploy config (default: $ORGANISM_CONFIG)"
    )
    p_wdrive.add_argument("--limit", type=int, default=10, help="Most Tickets to run in one pass")
    p_wdrive.set_defaults(func=_cmd_work)
    p_wreplies = work_sub.add_parser(
        "replies",
        parents=[store_option],
        help="Post queued GitHub replies, or record them as a dry run, per work.external_writes",
    )
    p_wreplies.add_argument(
        "--config", "-c", default=None, help="Deploy config (default: $ORGANISM_CONFIG)"
    )
    p_wreplies.add_argument(
        "--limit", type=int, default=50, help="Most replies to handle in one pass"
    )
    p_wreplies.set_defaults(func=_cmd_work)
    p_wruns = work_sub.add_parser(
        "runs", parents=[store_option], help="Each run of a Ticket, with the tail of its output"
    )
    p_wruns.add_argument("ticket")
    p_wruns.set_defaults(func=_cmd_work)
    p_wrerun = work_sub.add_parser(
        "rerun", parents=[store_option], help="Start again a Ticket that a restart interrupted"
    )
    p_wrerun.add_argument("ticket")
    p_wrerun.set_defaults(func=_cmd_work)

    # --- BrainBuilder bidirectional cross-link (organism-brainbuilder-v1) ---
    p_bb = sub.add_parser("brainbuilder", help="BrainBuilder bidirectional cross-link bridge")
    p_bb.add_argument(
        "--brainbuilder-root",
        default=None,
        help=r"Override BrainBuilder root (default: $BRAINBUILDER_ROOT or Z:\Projects\BrainBuilder)",
    )
    bb_sub = p_bb.add_subparsers(dest="bb_command", required=True)

    p_bb_stat = bb_sub.add_parser("status", help="Inspect BrainBuilder cross-link status")
    p_bb_stat.set_defaults(func=_cmd_brainbuilder)

    p_bb_models = bb_sub.add_parser("models", help="List discovered BrainBuilder models/bundles")
    p_bb_models.set_defaults(func=_cmd_brainbuilder)

    p_bb_comp = bb_sub.add_parser("components", help="Inspect BrainBuilder components.json summary")
    p_bb_comp.set_defaults(func=_cmd_brainbuilder)

    p_bb_plan = bb_sub.add_parser("plan", help="Request MoE/HEOS/Surgery plan from BrainBuilder CLI")
    p_bb_plan.add_argument("--kind", choices=["moe", "heos", "surgery"], default="heos")
    p_bb_plan.add_argument("--hardware", default="shivati")
    p_bb_plan.add_argument("--op", default=None)
    p_bb_plan.add_argument("--experts", type=int, default=None)
    p_bb_plan.add_argument("--top-k", dest="top_k", type=int, default=None)
    p_bb_plan.add_argument("--specialist", default=None)
    p_bb_plan.set_defaults(func=_cmd_brainbuilder)

    p_bb_heos = bb_sub.add_parser("heos-audit", help="Run HEOS v1 advisory-only hardware audit")
    p_bb_heos.add_argument("--no-watchdog", action="store_true")
    p_bb_heos.set_defaults(func=_cmd_brainbuilder)

    p_bb_imp = bb_sub.add_parser("import-model", help="Import a BrainBuilder model into Organism")
    p_bb_imp.add_argument("--model-id", required=True)
    p_bb_imp.set_defaults(func=_cmd_brainbuilder)

    p_bb_exp = bb_sub.add_parser("export-episode", help="Export an Organism episode to BrainBuilder")
    p_bb_exp.add_argument("--task-domain", required=True)
    p_bb_exp.add_argument("--prompt", required=True)
    p_bb_exp.add_argument("--response", required=True)
    p_bb_exp.add_argument("--fitness", type=float, default=0.9)
    p_bb_exp.add_argument("--run-id", default=None)
    p_bb_exp.add_argument("--unsafe", action="store_true")
    p_bb_exp.add_argument("--tags", nargs="*", default=[])
    p_bb_exp.set_defaults(func=_cmd_brainbuilder)


    # --- Organism Distributed Ultra-Scale Orchestrator (organism-scale-v1) ---
    scale_hw_parent = argparse.ArgumentParser(add_help=False)
    scale_hw_parent.add_argument(
        "--hardware", default="shivati", choices=["shivati", "multi-gpu", "cluster"]
    )
    scale_hw_parent.add_argument("--extra-nodes", dest="extra_nodes", type=int, default=0)

    p_sc = sub.add_parser("scale", help="Distributed ultra-scale & compositional expert planner")
    sc_sub = p_sc.add_subparsers(dest="scale_command", required=True)

    p_sc_plan = sc_sub.add_parser(
        "plan", parents=[scale_hw_parent], help="Plan physical, active, and virtual scale"
    )
    p_sc_plan.add_argument("--base-params", dest="base_params", default="4B")
    p_sc_plan.add_argument("--target-params", dest="target_params", default="1e303")
    p_sc_plan.add_argument("--top-k", dest="top_k", type=int, default=2)
    p_sc_plan.add_argument("--precision-bits", dest="precision_bits", type=int, default=4)
    p_sc_plan.set_defaults(func=_cmd_scale)

    p_sc_fed = sc_sub.add_parser(
        "federate", parents=[scale_hw_parent], help="Build compositional expert routing table"
    )
    p_sc_fed.add_argument("--target-params", dest="target_params", default="1e303")
    p_sc_fed.add_argument("--top-k", dest="top_k", type=int, default=2)
    p_sc_fed.set_defaults(func=_cmd_scale)

    p_sc_ver = sc_sub.add_parser(
        "verify",
        parents=[scale_hw_parent],
        help="Verify arbitrary-scale & VRAM-courtesy invariants",
    )
    p_sc_ver.add_argument("--target-params", dest="target_params", default="1e303")
    p_sc_ver.set_defaults(func=_cmd_scale)


    # --- Organism Native Brainy AI/ML Meta-Agent (brainy-meta-agent-v1) ---
    p_br = sub.add_parser("brainy", help="Brainy AI/ML & next-gen neural architecture meta-agent")
    p_br.add_argument("--meta-dir", dest="meta_dir", default=None)
    p_br.add_argument("--brainbuilder-root", dest="brainbuilder_root", default=None)
    br_sub = p_br.add_subparsers(dest="brainy_command", required=True)

    p_br_stat = br_sub.add_parser(
        "status", parents=[scale_hw_parent], help="Inspect Brainy & 8-model Meta-Ensemble status"
    )
    p_br_stat.set_defaults(func=_cmd_brainy)

    p_br_des = br_sub.add_parser(
        "design", parents=[scale_hw_parent], help="Design a neural architecture & PyTorch scaffold"
    )
    p_br_des.add_argument("--name", default="BrainyNextGenHybrid")
    p_br_des.add_argument("--family", default="hybrid_mamba_transformer")
    p_br_des.add_argument("--base-params", dest="base_params", default="4B")
    p_br_des.add_argument("--target-params", dest="target_params", default="4B")
    p_br_des.add_argument("--top-k", dest="top_k", type=int, default=2)
    p_br_des.add_argument("--precision-bits", dest="precision_bits", type=int, default=4)
    p_br_des.set_defaults(func=_cmd_brainy)

    p_br_fed = br_sub.add_parser(
        "federate",
        parents=[scale_hw_parent],
        help="Register a Brainy architecture into Organism's compositional federation",
    )
    p_br_fed.add_argument("--name", default="BrainyNextGenHybrid")
    p_br_fed.add_argument("--target-params", dest="target_params", default="1e303")
    p_br_fed.add_argument("--top-k", dest="top_k", type=int, default=2)
    p_br_fed.set_defaults(func=_cmd_brainy)

    p_br_voice = br_sub.add_parser(
        "voice",
        parents=[scale_hw_parent],
        help="Inspect real-time direct audio-token voice co-design config",
    )
    p_br_voice.set_defaults(func=_cmd_brainy)


    # --- gate (7-model blinded Promotion Gate MoE/MoA) ---
    p_gate = sub.add_parser("gate", help="7-model blinded Promotion Gate MoE/MoA engine")
    gate_sub = p_gate.add_subparsers(dest="gate_command", required=True)
    p_gate_st = gate_sub.add_parser("status", help="Inspect Promotion Gate bundle & ledger status")
    p_gate_st.add_argument("--bundle-dir", dest="bundle_dir", default=None)
    p_gate_st.add_argument("--ledger", default=None)
    p_gate_st.set_defaults(func=_cmd_gate)

    p_gate_ev = gate_sub.add_parser("evaluate", help="Evaluate a candidate model JSON")
    p_gate_ev.add_argument("--candidate", required=True)
    p_gate_ev.add_argument("--incumbent", default=None)
    p_gate_ev.add_argument("--record", action="store_true")
    p_gate_ev.add_argument("--bundle-dir", dest="bundle_dir", default=None)
    p_gate_ev.add_argument("--ledger", default=None)
    p_gate_ev.set_defaults(func=_cmd_gate)

    p_gate_ver = gate_sub.add_parser("verify", help="Verify Promotion Gate & adversarial invariants")
    p_gate_ver.add_argument("--bundle-dir", dest="bundle_dir", default=None)
    p_gate_ver.add_argument("--ledger", default=None)
    p_gate_ver.set_defaults(func=_cmd_gate)

    # --- mesh (Unified 6-Node Multi-Agent & Model Mesh) ---
    p_mesh = sub.add_parser("mesh", help="Unified 6-node multi-agent & model mesh router")
    mesh_sub = p_mesh.add_subparsers(dest="mesh_command", required=True)
    p_mesh_st = mesh_sub.add_parser("status", help="Show all 6 mesh nodes and handoff edges")
    p_mesh_st.set_defaults(func=_cmd_mesh)

    p_mesh_rt = mesh_sub.add_parser("route", help="Compute shortest-path cross-agent handoff route")
    p_mesh_rt.add_argument("--from", dest="source", required=True)
    p_mesh_rt.add_argument("--to", dest="target", required=True)
    p_mesh_rt.add_argument("--source-modality", dest="source_modality", default="text")
    p_mesh_rt.add_argument("--target-modality", dest="target_modality", default="text")
    p_mesh_rt.set_defaults(func=_cmd_mesh)

    p_mesh_ver = mesh_sub.add_parser("verify", help="Verify full 6-node mesh & recursive handoffs")
    p_mesh_ver.set_defaults(func=_cmd_mesh)

    args = parser.parse_args(list(argv) if argv is not None else None)
    try:
        return int(args.func(args))
    except Exception as e:
        logger.warning("main failed", exc_info=True)
        _print({"ok": False, "error": f"{type(e).__name__}: {e}"})
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

