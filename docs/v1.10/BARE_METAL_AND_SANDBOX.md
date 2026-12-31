# Organism v1.10 — Bare metal first + native sandbox

**Date:** 2026-10-25 (America/New_York)  
**Release:** v1.10.0  
**Constraints:** Organism naming · bio `may_actuate=False` · no Hybrid Studio · CPU Everywhere · **Docker not required**

## Goals

1. Run **100% bare metal**, inside **any VM**, and inside **any container system**.
2. Never rely on Docker; containers are an optional backend under `container_generic`.
3. Ship a **custom, natively built and integrated sandbox** so Organism can
   self-contain itself and all child processes effectively.

## A. Host portability

### Deploy profiles

| Profile | File | Notes |
|---|---|---|
| `bare_metal` | `deploy/config/bare_metal.yaml` | First-class physical host |
| `vm` | `deploy/config/vm.yaml` | Any hypervisor / cloud VM |
| `container_generic` | `deploy/config/container_generic.yaml` | Docker **or** Podman **or** CRI-O |
| `cpu_only` | `deploy/config/cpu_only.yaml` | Alias of bare-metal CPU defaults |

### Detection

`organism_sdk.host.detect_host()` inspects `/.dockerenv`, `/run/.containerenv`,
cgroup markers, DMI/CPU hypervisor flags. Override with
`ORGANISM_FORCE_HOST_KIND=bare_metal|vm|container|unknown`.

`organism status` (and Desktop Ops) always include:

- `host_kind`, `host` (full facts)
- `docker_required: false`
- `sandbox` (native capabilities + policies)

### Install paths

```bash
# Bare / VM (preferred)
sudo ./deploy/bare/install.sh /opt/organism
sudo systemctl enable --now organism

# venv only (no root, no Docker)
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]" -c constraints-dev.txt
PYTHONPATH=sdk/python:modules:. .venv/bin/python -m organism_sdk \
  serve -c deploy/config/bare_metal.yaml
```

### Containers (optional)

```bash
podman build -f deploy/container/Containerfile -t organism:cpu .
# or: docker build -f deploy/container/Containerfile -t organism:cpu .
```

`deploy/Dockerfile` remains an **example** only. CI Docker/OCI jobs are
`continue-on-error` and never block required gates
(`.github/workflows/ci.yml` → `docker_optional`,
`.github/workflows/container-optional.yml`).

## B. Native Organism Sandbox

Module: `organism_sdk.sandbox`

| Piece | Role |
|---|---|
| `SandboxPolicy` | CPU / RSS / time / fds / nproc / network allowlist / ns flags |
| `ProcessJail` | subprocess + rlimits + optional Linux `unshare` (user/mount[/pid/net]) |
| `OrganismSandbox` | status / run / wrap_self / self_check / generative compose |
| `SandboxAuditLog` | ring buffer → `TraceEmitter.emit_sandbox` |

### Behavior

- **Linux:** rlimits + best-effort namespaces; degrade when caps missing.
- **Windows:** an AppContainer and a job object, when the policy selects them. See
  [Windows: AppContainer and a job object](#windows-appcontainer-and-a-job-object).
  Without that selection, Windows runs as before: no containment, and the result says so.
- **macOS / restricted VMs / nested containers:** rlimits when available;
  namespaces marked degraded; spawn + shell-escape refuse still work.
- **Self-sandbox:** `wrap_self` / `SandboxPolicy.self_containment()` for worker
  pool, generative, soak, federation children.
- **Generative:** existing `SafeSandbox` (AST) composes via
  `run_under_organism_jail` / `OrganismSandbox.run_generative_source`.
- **CPU Everywhere:** no GPU hard-dep. **Docker never required.**

### Windows: AppContainer and a job object

Module `organism_sdk.sandbox.windows`. `ProcessJail` uses it when the policy selects it.
Nothing here needs administrator rights.

| Setting (env var) | Manual (default) | Auto |
|---|---|---|
| `windows_isolation` (`ORGANISM_JAIL_WINDOWS_ISOLATION`) | The provider is exactly `windows_provider`. A run whose provider cannot be created is refused. | AppContainer when this host can create one. Otherwise the run goes on without it, and `degraded` says `windows_containment_unavailable`. |
| `windows_provider` (`ORGANISM_JAIL_WINDOWS_PROVIDER`) | `appcontainer`, or `none`. The default is no Windows containment, as before. | Ignored. |
| `windows_read_paths`, `windows_write_paths` | Granted to the run's container, and revoked when it ends. | Same. |

To turn it on with the defaults: `ORGANISM_JAIL_WINDOWS_PROVIDER=appcontainer`.

What a run gets:

- **Files.** The child reads and writes only the granted paths, plus the system folders that every
  app can read. Verified: a file on `X:` and a file in a scratch folder were both denied to the child.
- **Network.** `allow_network=False` gives no network at all, loopback included (verified against a
  live listener). `allow_network=True` gives outbound to any host (the `internetClient` capability).
  An allowlist cannot be enforced on Windows, so `enforce_network` is refused in both modes. The work
  executor therefore still refuses to run here.
- **Resources.** A job object caps each process's committed memory (`max_rss_mb`), the active
  process count (`max_nproc`) and per-process user CPU time (`cpu_time_s`), and applies UI
  restrictions. The whole process tree is killed on timeout and when the job closes. The memory limit
  is enforced: a 900 MB allocation fails under a 256 MB cap (verified). Windows has no per-process
  RSS or open-file limit, so `max_fds` is reported as `max_fds_not_applied_windows`.
- **Environment.** `USERPROFILE`, `LOCALAPPDATA`, `APPDATA`, `TEMP` and `TMP` point into the
  container's own folder, so the child never sees the real profile. `LOCALAPPDATA` and `APPDATA`
  are the ones that matter: with an explicit environment block, the launch fails with error 203 unless
  they point into the container folder (verified).
- **Reporting.** `JailResult.provider` and `JailResult.isolation_applied` say what the run got.
- **Grants.** Each grant is recorded in a per-process journal under
  `%LOCALAPPDATA%\Organism\sandbox\grants` before it is made. The journal is cleared when the run ends.
  A journal left by a process that has exited is swept at the start of the next run.

Not done yet:

- **Python children.** Verified: `python -c` runs under AppContainer when the interpreter's venv and
  base install folders are passed in `windows_read_paths`. Without them the launch fails with
  "failed to locate pyvenv.cfg: Access is denied". The grant takes about 3 seconds per run for a base
  install this size. The venv launcher writes a "Failed to find real location" warning to stderr,
  which does not stop the run.
- **Persistent runtime grants.** There is no one-time `prepare` step for runtime folders yet.
- **Network allowlist.** A host allowlist would need the egress proxy, which listens on loopback.
  AppContainer blocks loopback unless the container is given a loopback exemption. I have not checked
  whether setting one needs administrator rights. This is not built.

### CLI

```bash
organism sandbox status
organism sandbox self-check
organism sandbox run -- python -c "print('jailed')"
organism sandbox run --self-sandbox -- ./scripts/soak_target.sh
```

### Desktop

Ops panel: host badge, sandbox badge, **Sandbox self-check** button.

### Safety

- Shell escape (`/bin/sh`, bash, powershell as argv0; `-c` + `os.system` patterns) refused.
- Env scrub of cloud/LLM key prefixes inside jail.
- Bio `may_actuate` never set by sandbox policy.
- Audit events are first-class traces (`SandboxTraceEntry`).

## Gates

- `v110:bare_sandbox` — `sdk/python/tests/test_v110_bare_sandbox.py`
- `v110:desktop_ops_sandbox` — `desktop/tests/test_v110_ops_sandbox.py`
- `v113:windows_sandbox` — `sdk/python/tests/test_v113_windows_sandbox.py` (31 tests; 10 of them
  run real AppContainer children and need Windows)

## Non-goals (unchanged)

Real neuromorphic silicon, wet-lab GPIO actuation, production WAN BFT+TPM,
Hybrid Studio UI, hosted LLM provider account.
