"""Windows containment: the provider choice, the grant journal, and (on Windows) real runs.

The choice, the journal and the environment are tested everywhere, with the Windows branch faked.
The runs need Windows and are skipped elsewhere.
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from organism_sdk.sandbox import windows as w
from organism_sdk.sandbox.jail import JailResult, ProcessJail, capabilities
from organism_sdk.sandbox.policy import SandboxPolicy

WIN_ONLY = pytest.mark.skipif(sys.platform != "win32", reason="runs the AppContainer provider")
FINDSTR = r"C:\Windows\System32\findstr.exe"
CURL = r"C:\Windows\System32\curl.exe"
CMD = r"C:\Windows\System32\cmd.exe"


def _fake_windows(
    monkeypatch: pytest.MonkeyPatch, *, probe_ok: bool, why: str = "no AppContainer"
) -> None:
    """Make the choice see a Windows host that can, or cannot, create a container."""
    monkeypatch.setattr(w, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(w, "probe", lambda: (probe_ok, "" if probe_ok else why))


# --- the policy: manual is the default, and bad values fail loudly ----------------------------------


def test_manual_with_no_provider_is_the_default() -> None:
    policy = SandboxPolicy()
    assert policy.windows_isolation == "manual"
    assert policy.windows_provider is None
    assert policy.windows_read_paths == ()
    assert policy.windows_write_paths == ()


def test_a_bad_isolation_mode_or_provider_is_refused_at_construction() -> None:
    with pytest.raises(ValueError, match="windows_isolation"):
        SandboxPolicy(windows_isolation="sometimes")
    with pytest.raises(ValueError, match="windows_provider"):
        SandboxPolicy(windows_provider="docker")


def test_the_environment_sets_the_windows_toggles(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ORGANISM_JAIL_WINDOWS_ISOLATION", "AUTO")
    monkeypatch.setenv("ORGANISM_JAIL_WINDOWS_PROVIDER", "AppContainer")
    policy = SandboxPolicy.from_env()
    assert policy.windows_isolation == "auto"
    assert policy.windows_provider == "appcontainer"


def test_an_empty_environment_value_keeps_the_manual_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ORGANISM_JAIL_WINDOWS_ISOLATION", "")
    monkeypatch.setenv("ORGANISM_JAIL_WINDOWS_PROVIDER", "")
    policy = SandboxPolicy.from_env()
    assert policy.windows_isolation == "manual"
    assert policy.windows_provider is None


def test_the_policy_dict_lists_the_windows_paths() -> None:
    policy = SandboxPolicy(windows_read_paths=("C:/a",), windows_write_paths=("C:/b",))
    d = policy.as_dict()
    assert d["windows_read_paths"] == ["C:/a"]
    assert d["windows_write_paths"] == ["C:/b"]


# --- the choice, with the Windows branch faked -------------------------------------------------------


def test_off_windows_nothing_is_chosen_and_nothing_is_reported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(w, "sys", SimpleNamespace(platform="linux"))
    policy = SandboxPolicy(windows_isolation="auto", windows_provider="appcontainer")
    assert w.select_provider(policy) == (None, None, [])


def test_manual_none_runs_without_containment_and_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_windows(monkeypatch, probe_ok=True)
    assert w.select_provider(SandboxPolicy()) == (None, None, ["windows_containment_off"])


def test_manual_appcontainer_is_used_when_the_host_can_make_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _fake_windows(monkeypatch, probe_ok=True)
    policy = SandboxPolicy(windows_provider="appcontainer")
    assert w.select_provider(policy) == ("appcontainer", None, [])


def test_manual_appcontainer_on_a_host_that_cannot_make_one_refuses(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _fake_windows(monkeypatch, probe_ok=False, why="Windows 7")
    provider, refusal, degraded = w.select_provider(SandboxPolicy(windows_provider="appcontainer"))
    assert provider is None
    assert refusal is not None and "cannot create one" in refusal and "Windows 7" in refusal
    assert degraded == []


def test_auto_takes_appcontainer_when_available_and_ignores_the_provider_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _fake_windows(monkeypatch, probe_ok=True)
    policy = SandboxPolicy(windows_isolation="auto", windows_provider="none")
    assert w.select_provider(policy) == ("appcontainer", None, [])


def test_auto_runs_without_containment_when_unavailable_and_reports_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _fake_windows(monkeypatch, probe_ok=False)
    policy = SandboxPolicy(windows_isolation="auto")
    assert w.select_provider(policy) == (None, None, ["windows_containment_unavailable"])


def test_the_network_allowlist_is_refused_on_windows_in_either_mode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _fake_windows(monkeypatch, probe_ok=True)
    for mode in ("manual", "auto"):
        policy = SandboxPolicy(
            windows_isolation=mode, windows_provider="appcontainer", enforce_network=True
        )
        provider, refusal, _ = w.select_provider(policy)
        assert provider is None
        assert refusal is not None and "needs Linux" in refusal


def test_a_run_that_asks_for_a_missing_container_is_refused_before_it_starts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _fake_windows(monkeypatch, probe_ok=False, why="Windows 7")
    result = ProcessJail(SandboxPolicy(windows_provider="appcontainer")).run(
        [sys.executable, "-c", "pass"]
    )
    assert result.ok is False
    assert "cannot create one" in (result.refused or "")


def test_a_run_with_no_provider_on_a_fake_windows_host_says_containment_is_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _fake_windows(monkeypatch, probe_ok=True)
    result = ProcessJail(SandboxPolicy(label="t")).run([sys.executable, "-c", "pass"])
    assert result.ok, result.stderr
    assert result.provider is None
    assert "windows_containment_off" in result.degraded


def test_the_result_dict_names_the_provider_and_what_was_applied() -> None:
    d = JailResult(ok=True, provider="appcontainer", isolation_applied=["network:none"]).as_dict()
    assert d["provider"] == "appcontainer"
    assert d["isolation_applied"] == ["network:none"]


def test_capabilities_report_the_windows_provider_keys() -> None:
    caps = capabilities()
    for key in ("windows_job_objects", "windows_appcontainer", "windows_provider"):
        assert key in caps
    if sys.platform != "win32":
        assert caps["windows_appcontainer"] is False
        assert caps["windows_provider"] is None


# --- the environment of the child --------------------------------------------------------------------


def test_the_child_environment_points_profile_paths_into_the_container_folder() -> None:
    folder = str(Path("C:/profile/AC"))
    base = {
        "PATH": "C:/bin",
        "SYSTEMROOT": "C:/Windows",
        "USERPROFILE": "C:/Users/someone",
        "HOME": "C:/Users/someone",
        "HOMEPATH": "/Users/someone",
        "TEMP": "C:/Users/someone/AppData/Local/Temp",
        "SECRET_NOT_ALLOWED": "x",
    }
    env = w.profile_env(base, folder)
    assert env["PATH"] == "C:/bin"
    assert env["SYSTEMROOT"] == "C:/Windows"
    assert env["USERPROFILE"] == folder
    assert env["HOME"] == folder
    assert env["TEMP"] == env["TMP"] == env["TMPDIR"] == str(Path(folder) / "Temp")
    assert env["LOCALAPPDATA"] == str(Path(folder) / "Local")
    assert env["APPDATA"] == str(Path(folder) / "Roaming")
    assert "HOMEPATH" not in env
    assert "someone" not in " ".join(env.values())


# --- the grant journal: recorded before the grant, removed after, swept when the process is gone ------


@pytest.fixture
def journal_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    return tmp_path


@pytest.fixture
def fake_icacls(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    calls: list[list[str]] = []

    def run(args: list[str]) -> tuple[int, str]:
        calls.append(list(args))
        return 0, ""

    monkeypatch.setattr(w, "_icacls", run)
    return calls


def test_a_grant_is_journaled_and_then_revoked(
    journal_home: Path, fake_icacls: list[list[str]], tmp_path: Path
) -> None:
    target = tmp_path / "data"
    target.mkdir()
    journal = w._Journal(4242)
    assert journal.grant("S-1-15-2-1", str(target), "RX") is None
    assert json.loads(
        (journal_home / "Organism" / "sandbox" / "grants" / "grants-4242.json").read_text()
    )
    assert fake_icacls[-1][1:] == ["/grant", "*S-1-15-2-1:(OI)(CI)RX"]
    assert journal.revoke_all() == []
    assert fake_icacls[-1][1:] == ["/remove", "*S-1-15-2-1"]
    assert not (journal_home / "Organism" / "sandbox" / "grants" / "grants-4242.json").exists()


def test_a_grant_that_fails_leaves_no_entry(
    journal_home: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(w, "_icacls", lambda _args: (5, "Access is denied."))
    journal = w._Journal(4343)
    reason = journal.grant("S-1-15-2-1", str(tmp_path), "M")
    assert reason is not None and "Access is denied" in reason
    assert journal.entries == []


def test_a_revoke_that_fails_stays_in_the_journal_for_the_next_sweep(
    journal_home: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    target = tmp_path / "keep"
    target.mkdir()
    monkeypatch.setattr(w, "_icacls", lambda args: (0, "") if args[1] == "/grant" else (1, "busy"))
    journal = w._Journal(4444)
    assert journal.grant("S-1-15-2-9", str(target), "RX") is None
    assert journal.revoke_all() == [str(target.resolve())]
    assert json.loads(
        (journal_home / "Organism" / "sandbox" / "grants" / "grants-4444.json").read_text()
    )


def test_a_sweep_revokes_only_the_grants_of_processes_that_have_gone(
    journal_home: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_icacls: list[list[str]],
    tmp_path: Path,
) -> None:
    folder = journal_home / "Organism" / "sandbox" / "grants"
    folder.mkdir(parents=True)
    dead = {"sid": "S-1-15-2-7", "path": str(tmp_path / "old"), "rights": "(OI)(CI)RX"}
    alive = {"sid": "S-1-15-2-8", "path": str(tmp_path / "busy"), "rights": "M"}
    (folder / "grants-111.json").write_text(json.dumps([dead]))
    (folder / "grants-222.json").write_text(json.dumps([alive]))
    monkeypatch.setattr(w, "_pid_alive", lambda pid: pid == 222)
    cleaned = w.sweep_stale_grants()
    assert cleaned == [str(tmp_path / "old")]
    assert [call[1:] for call in fake_icacls] == [["/remove", "*S-1-15-2-7"]]
    assert not (folder / "grants-111.json").exists()
    assert (folder / "grants-222.json").exists()


# --- real runs (Windows only) ------------------------------------------------------------------------


def _policy(**kw: object) -> SandboxPolicy:
    base: dict[str, object] = {
        "label": "test",
        "timeout_s": 20,
        "max_rss_mb": 256,
        "cpu_time_s": 10,
        "max_nproc": 16,
        "windows_provider": "appcontainer",
    }
    base.update(kw)
    return SandboxPolicy(**base)  # type: ignore[arg-type]


@WIN_ONLY
def test_a_granted_file_reads_and_an_ungranted_one_is_denied(tmp_path: Path) -> None:
    granted = tmp_path / "granted"
    granted.mkdir()
    (granted / "in.txt").write_text("granted-content\n")
    ungranted = tmp_path / "ungranted"
    ungranted.mkdir()
    (ungranted / "secret.txt").write_text("ungranted-secret\n")
    policy = _policy(windows_read_paths=(str(granted),))

    ok = ProcessJail(policy).run([FINDSTR, ".", str(granted / "in.txt")])
    assert ok.ok, ok.stderr
    assert "granted-content" in ok.stdout
    assert ok.provider == "appcontainer"
    assert "fs:per_run_grants" in ok.isolation_applied

    denied = ProcessJail(policy).run([FINDSTR, ".", str(ungranted / "secret.txt")])
    assert denied.ok is False
    assert "ungranted-secret" not in denied.stdout


@WIN_ONLY
def test_the_network_is_none_by_default(tmp_path: Path) -> None:
    result = ProcessJail(_policy()).run([CURL, "-m", "4", "-sS", "http://1.1.1.1/"])
    assert result.ok is False
    assert "network:none" in result.isolation_applied


@WIN_ONLY
def test_a_timeout_kills_the_whole_run() -> None:
    # A hundred million empty loop passes take minutes, so the two-second timeout is what ends it.
    started = time.perf_counter()
    result = ProcessJail(_policy(timeout_s=2, deny_shell_escape=False)).run(
        [CMD, "/c", "for /L %i in (1,1,100000000) do @rem"]
    )
    assert result.timed_out is True
    assert result.ok is False
    assert time.perf_counter() - started < 30


@WIN_ONLY
def test_the_job_object_limits_are_reported_as_applied() -> None:
    result = ProcessJail(_policy()).run([FINDSTR, "x", r"C:\Windows\win.ini"])
    for applied in ("job:memory", "job:active_processes", "job:user_time", "job:kill_on_close"):
        assert applied in result.isolation_applied
    assert "max_fds_not_applied_windows" in result.degraded


@WIN_ONLY
def test_a_grant_that_cannot_be_made_refuses_the_run(tmp_path: Path) -> None:
    missing = tmp_path / "does-not-exist"
    result = ProcessJail(_policy(windows_read_paths=(str(missing),))).run(
        [FINDSTR, "x", r"C:\Windows\win.ini"]
    )
    assert result.ok is False
    assert "could not grant read" in (result.refused or "")


@WIN_ONLY
def test_the_child_sees_the_container_profile_not_the_user_profile(tmp_path: Path) -> None:
    policy = _policy(deny_shell_escape=False)
    result = ProcessJail(policy).run([CMD, "/c", "echo", "%USERPROFILE%"])
    assert result.ok, result.stderr
    line = result.stdout.strip()
    assert "\\Packages\\" in line and line.endswith("\\AC")


@WIN_ONLY
def test_the_grants_and_the_profile_are_gone_after_the_run(tmp_path: Path) -> None:
    granted = tmp_path / "granted"
    granted.mkdir()
    (granted / "in.txt").write_text("x\n")
    result = ProcessJail(_policy(windows_read_paths=(str(granted),))).run(
        [FINDSTR, ".", str(granted / "in.txt")]
    )
    assert result.ok, result.stderr
    acl = subprocess.run(
        ["icacls", str(granted)], capture_output=True, text=True, check=False
    ).stdout
    assert "S-1-15-2-" not in acl
    assert not w.journal_dir().exists() or not any(w.journal_dir().glob("grants-*.json"))


@WIN_ONLY
def test_an_error_from_on_start_reaches_the_caller_and_the_child_is_stopped() -> None:
    def refuse(pid: int) -> None:
        raise OSError("caller failed")

    started = time.perf_counter()
    with pytest.raises(OSError, match="caller failed"):
        ProcessJail(_policy(timeout_s=20, deny_shell_escape=False)).run(
            [CMD, "/c", "for /L %i in (1,1,100000000) do @rem"], on_start=refuse
        )
    assert time.perf_counter() - started < 15


@WIN_ONLY
def test_a_python_child_runs_when_its_interpreter_folders_are_granted() -> None:
    # The interpreter and its base install are the folders an RLM child needs to start.
    policy = _policy(windows_read_paths=(sys.prefix, sys.base_prefix))
    result = ProcessJail(policy).run([sys.executable, "-c", "print(1 + 1)"])
    assert result.ok, result.stderr
    assert result.stdout.strip() == "2"
    assert result.provider == "appcontainer"


@WIN_ONLY
def test_the_memory_limit_stops_an_allocation_beyond_it() -> None:
    policy = _policy(max_rss_mb=256, windows_read_paths=(sys.prefix, sys.base_prefix), timeout_s=60)
    result = ProcessJail(policy).run(
        [sys.executable, "-c", "x = bytearray(900 * 1024 * 1024); print('allocated')"]
    )
    assert result.ok is False
    assert "allocated" not in result.stdout
    assert "job:memory" in result.isolation_applied
