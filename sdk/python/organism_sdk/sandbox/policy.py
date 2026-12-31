"""Sandbox policy — resource caps, network allowlist, escape denials."""

from __future__ import annotations

import os
from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class SandboxPolicy:
    """Containment policy for Organism process jails.

    CPU Everywhere: no GPU fields. Bio may_actuate never enabled here.
    """

    # Wall-clock timeout for a child job (seconds)
    timeout_s: float = 30.0
    # Address-space / RSS soft cap (MB); None = no RLIMIT_AS
    max_rss_mb: int | None = 512
    # CPU time soft+hard (seconds); None = unset
    cpu_time_s: int | None = 30
    # Max open file descriptors
    max_fds: int | None = 64
    # Max child processes (RLIMIT_NPROC); None = unset
    max_nproc: int | None = 32
    # Network: empty allowlist = deny all outbound sockets (best-effort)
    network_allowlist: list[str] = field(default_factory=list)
    allow_network: bool = False
    # Enforce the allowlist. The child gets its own network namespace, with no route out, and
    # reaches only the listed hosts, through an egress proxy on a Unix socket. Linux only, and the
    # jail refuses rather than run open. Off by default; see organism_sdk/sandbox/egress.py.
    enforce_network: bool = False
    # OC-5: create CLONE_NEWNET when network is denied. None → True when allow_network is False.
    # Never silently claim isolation: JailResult.degraded / capabilities report the truth.
    isolate_network: bool | None = None
    # When True with isolate_network, refuse the run if a net namespace cannot be made (fail closed).
    require_network_isolation: bool = False
    # Attempt Linux user/mount/pid/net namespaces when available
    use_namespaces: bool = True
    # Deny shell / interpreter escape patterns in argv
    deny_shell_escape: bool = True
    # Working directory for the child (None = inherit, remapped if ns)
    workdir: str | None = None
    # Extra env cleared in child (security)
    scrub_env_prefixes: tuple[str, ...] = ("AWS_", "OPENAI_", "ORGANISM_LLM_API_KEY")
    # When set, the child gets only these variables and a minimal base, and inherits nothing else
    env_allowlist: tuple[str, ...] | None = None
    # Label for audit
    label: str = "default"
    # Self-sandbox: Organism wrapping its own workers
    self_sandbox: bool = False
    # OC-10: CPU rate / affinity / nice / seccomp (best-effort; degraded when unavailable)
    cpu_quota: float | None = None  # fraction of one CPU, via cgroup v2 cpu.max when delegated
    cpu_affinity: tuple[int, ...] | None = None  # os.sched_setaffinity
    nice: int | None = None
    seccomp_profile: str | None = None  # "minimal" | None; applied when libseccomp is present
    # OC-11: device allow-list (interface only). Empty = CPU only (CPU Everywhere).
    devices: tuple[str, ...] = ()
    # Windows containment (organism_sdk/sandbox/windows.py): an AppContainer per run, under a job object.
    # "manual" (the default) uses exactly the provider in windows_provider, and refuses a run whose
    # provider cannot be created here. "auto" uses AppContainer when this host can create one, and
    # otherwise runs without it and says so in the result. windows_provider is ignored in auto.
    windows_isolation: str = "manual"
    # manual only: "appcontainer", or "none" (also None) for no Windows containment, as before.
    windows_provider: str | None = None
    # Paths the container may read, and paths it may also write. Granted for this run only.
    windows_read_paths: tuple[str, ...] = ()
    windows_write_paths: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.windows_isolation not in ("manual", "auto"):
            raise ValueError(
                f"windows_isolation must be 'manual' or 'auto', not {self.windows_isolation!r}"
            )
        if self.windows_provider not in (None, "none", "appcontainer"):
            raise ValueError(
                f"windows_provider must be 'appcontainer' or 'none', not {self.windows_provider!r}"
            )

    def effective_isolate_network(self) -> bool:
        """OC-5: isolate when explicitly set, else when network is denied."""
        if self.isolate_network is not None:
            return bool(self.isolate_network)
        return not self.allow_network

    def as_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["scrub_env_prefixes"] = list(self.scrub_env_prefixes)
        if self.env_allowlist is not None:
            d["env_allowlist"] = list(self.env_allowlist)
        d["devices"] = list(self.devices)
        if self.cpu_affinity is not None:
            d["cpu_affinity"] = list(self.cpu_affinity)
        d["windows_read_paths"] = list(self.windows_read_paths)
        d["windows_write_paths"] = list(self.windows_write_paths)
        d["effective_isolate_network"] = self.effective_isolate_network()
        return d

    @classmethod
    def from_env(cls, **overrides: Any) -> SandboxPolicy:
        def _f(name: str, default: float) -> float:
            raw = os.environ.get(name)
            return float(raw) if raw not in (None, "") else default

        def _i(name: str, default: int | None) -> int | None:
            raw = os.environ.get(name)
            if raw in (None, ""):
                return default
            return int(raw)

        def _b(name: str, default: bool) -> bool:
            raw = os.environ.get(name)
            if raw in (None, ""):
                return default
            return raw.strip().lower() in ("1", "true", "yes", "on")

        isolation = (os.environ.get("ORGANISM_JAIL_WINDOWS_ISOLATION") or "manual").strip().lower()
        provider = (os.environ.get("ORGANISM_JAIL_WINDOWS_PROVIDER") or "").strip().lower()
        base = cls(
            timeout_s=_f("ORGANISM_JAIL_TIMEOUT_S", 30.0),
            max_rss_mb=_i("ORGANISM_JAIL_MAX_RSS_MB", 512),
            cpu_time_s=_i("ORGANISM_JAIL_CPU_TIME_S", 30),
            max_fds=_i("ORGANISM_JAIL_MAX_FDS", 64),
            max_nproc=_i("ORGANISM_JAIL_MAX_NPROC", 32),
            allow_network=_b("ORGANISM_JAIL_ALLOW_NETWORK", False),
            use_namespaces=_b("ORGANISM_JAIL_NAMESPACES", True),
            deny_shell_escape=_b("ORGANISM_JAIL_DENY_SHELL", True),
            windows_isolation=isolation,
            windows_provider=provider or None,
        )
        for k, v in overrides.items():
            if hasattr(base, k):
                setattr(base, k, v)
        return base

    @classmethod
    def generative(cls) -> SandboxPolicy:
        """Tight policy for generative code drafts."""
        return cls.from_env(
            timeout_s=float(os.environ.get("ORGANISM_SANDBOX_TIMEOUT_S", "2") or 2),
            max_rss_mb=int(os.environ.get("ORGANISM_SANDBOX_MAX_RSS_MB", "256") or 256),
            cpu_time_s=5,
            max_fds=32,
            max_nproc=8,
            allow_network=False,
            label="generative",
            self_sandbox=False,
        )

    @classmethod
    def self_containment(cls) -> SandboxPolicy:
        """Policy for Organism wrapping its own worker pool / soak / federation children."""
        return cls.from_env(
            timeout_s=float(os.environ.get("ORGANISM_SELF_JAIL_TIMEOUT_S", "600") or 600),
            max_rss_mb=int(os.environ.get("ORGANISM_SELF_JAIL_MAX_RSS_MB", "2048") or 2048),
            cpu_time_s=int(os.environ.get("ORGANISM_SELF_JAIL_CPU_TIME_S", "600") or 600),
            max_fds=256,
            max_nproc=128,
            allow_network=False,
            label="self_containment",
            self_sandbox=True,
        )

    @classmethod
    def work_executor(cls) -> SandboxPolicy:
        """Policy for the coding-agent CLI that the work agent runs for a Ticket (v1.12 W5).

        The network allowlist names the CLI's API host and the forge's hosts, and the jail enforces
        it: the child reaches those hosts through an egress proxy and nothing else. The child gets
        only `ANTHROPIC_API_KEY` from the environment, by name.
        """
        return cls(
            timeout_s=1800.0,
            max_rss_mb=4096,
            cpu_time_s=1800,
            max_fds=256,
            max_nproc=128,
            network_allowlist=["api.anthropic.com", "api.github.com", "github.com"],
            allow_network=True,
            enforce_network=True,
            use_namespaces=True,
            deny_shell_escape=True,
            env_allowlist=("ANTHROPIC_API_KEY",),
            label="work_executor",
            self_sandbox=False,
        )


# Patterns refused when deny_shell_escape is on (argv / shell strings)
SHELL_ESCAPE_PATTERNS: tuple[str, ...] = (
    "/bin/sh",
    "/bin/bash",
    "/bin/zsh",
    "/bin/dash",
    "cmd.exe",
    "powershell",
    "pwsh",
    "os.system",
    "subprocess",
    "pty.spawn",
)
