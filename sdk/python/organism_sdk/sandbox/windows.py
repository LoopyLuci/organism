"""Windows containment: one AppContainer per run, under a job object.

Importing this module is safe on every platform. Nothing here touches Windows APIs unless the host is
Windows. The jail (jail.py) decides whether to use it, from the policy (policy.py).

What a run gets, and what it does not (see docs/v1.10/BARE_METAL_AND_SANDBOX.md, "Windows"):

- Files: the child is a new AppContainer with its own SID. Outside the system folders, it can reach
  only the paths granted to that SID for this run. Grants are icacls ACEs, added before the child
  starts and removed after it ends. A grant that cannot be made refuses the run.
- Network: with no capability the child has no network at all, loopback included. With the
  internetClient capability it has outbound to any host. A host allowlist cannot be enforced here,
  so the caller refuses one.
- Resources: a job object caps each process's committed memory, the process count and each process's
  user CPU time, applies UI restrictions, and kills the whole tree on timeout or when the job closes.
  Windows has no per-process RSS or open-file limit, so the caller reports those as not applied.
- Administrator rights are not needed. The grants are journaled per process. A journal whose process
  has exited is swept, and its grants removed, at the start of the next run.
"""

from __future__ import annotations

import contextlib
import ctypes
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from organism_sdk.sandbox.policy import SandboxPolicy

INTERNET_CLIENT_SID = "S-1-15-3-1"  # the capability that allows outbound network, to any host
PROFILE_VARS = (
    "USERPROFILE",
    "HOME",
    "HOMEDRIVE",
    "HOMEPATH",
    "LOCALAPPDATA",
    "APPDATA",
    "TEMP",
    "TMP",
    "TMPDIR",
)
STILL_ACTIVE = 259
WAIT_TIMEOUT = 0x102
ERROR_ACCESS_DENIED = 5
INVALID_HANDLE = ctypes.c_void_p(-1).value  # what CreateFileW returns on failure, as an integer
MB = 1024 * 1024


@dataclass(frozen=True)
class ContainerSpec:
    """What one run is allowed. Built by the jail from the policy."""

    read_paths: tuple[str, ...] = ()
    write_paths: tuple[str, ...] = ()
    allow_internet: bool = False
    memory_mb: int | None = None  # per process, committed memory (not RSS)
    max_processes: int | None = None  # the job's active-process limit
    cpu_time_s: int | None = None  # per process, user CPU time
    timeout_s: float = 30.0


@dataclass
class ContainerRun:
    exit_code: int | None = None
    stdout: bytes = b""
    stderr: bytes = b""
    timed_out: bool = False
    refused: str | None = None
    spawn_error: int | None = None
    pid: int | None = None
    duration_ms: float = 0.0
    applied: list[str] = field(default_factory=list)
    degraded: list[str] = field(default_factory=list)


def _profile_name(tag: str) -> str:
    return f"organism.{tag}.{uuid.uuid4().hex[:16]}"


def profile_env(base: Mapping[str, str], folder: str) -> dict[str, str]:
    """The child's environment: the caller's variables, with every profile path moved into the
    container's own folder, so the child never sees the user's real profile."""
    drop = {name.upper() for name in PROFILE_VARS}
    env = {k: v for k, v in base.items() if k.upper() not in drop}
    local = os.path.join(folder, "Local")
    roaming = os.path.join(folder, "Roaming")
    temp = os.path.join(folder, "Temp")
    env.update(
        {
            "USERPROFILE": folder,
            "HOME": folder,
            "LOCALAPPDATA": local,
            "APPDATA": roaming,
            "TEMP": temp,
            "TMP": temp,
            "TMPDIR": temp,
        }
    )
    env.setdefault("SYSTEMROOT", os.environ.get("SYSTEMROOT", r"C:\Windows"))
    return env


# --- Windows API bindings (loaded only on Windows) -------------------------------------------------


@lru_cache(maxsize=1)
def _load() -> SimpleNamespace:
    if sys.platform != "win32":
        raise OSError("Windows containment needs Windows")
    import ctypes
    from ctypes import wintypes as wt

    pvoid = ctypes.c_void_p
    userenv = ctypes.WinDLL("userenv", use_last_error=True)
    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    ole = ctypes.WinDLL("ole32", use_last_error=True)

    class SID_AND_ATTRIBUTES(ctypes.Structure):
        _fields_ = [("Sid", pvoid), ("Attributes", wt.DWORD)]

    class SECURITY_CAPABILITIES(ctypes.Structure):
        _fields_ = [
            ("AppContainerSid", pvoid),
            ("Capabilities", ctypes.POINTER(SID_AND_ATTRIBUTES)),
            ("CapabilityCount", wt.DWORD),
            ("Reserved", wt.DWORD),
        ]

    class STARTUPINFOW(ctypes.Structure):
        _fields_ = [
            ("cb", wt.DWORD),
            ("lpReserved", wt.LPWSTR),
            ("lpDesktop", wt.LPWSTR),
            ("lpTitle", wt.LPWSTR),
            ("dwX", wt.DWORD),
            ("dwY", wt.DWORD),
            ("dwXSize", wt.DWORD),
            ("dwYSize", wt.DWORD),
            ("dwXCountChars", wt.DWORD),
            ("dwYCountChars", wt.DWORD),
            ("dwFillAttribute", wt.DWORD),
            ("dwFlags", wt.DWORD),
            ("wShowWindow", wt.WORD),
            ("cbReserved2", wt.WORD),
            ("lpReserved2", ctypes.POINTER(ctypes.c_byte)),
            ("hStdInput", wt.HANDLE),
            ("hStdOutput", wt.HANDLE),
            ("hStdError", wt.HANDLE),
        ]

    class STARTUPINFOEXW(ctypes.Structure):
        _fields_ = [("StartupInfo", STARTUPINFOW), ("lpAttributeList", pvoid)]

    class PROCESS_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("hProcess", wt.HANDLE),
            ("hThread", wt.HANDLE),
            ("dwProcessId", wt.DWORD),
            ("dwThreadId", wt.DWORD),
        ]

    class SECURITY_ATTRIBUTES(ctypes.Structure):
        _fields_ = [
            ("nLength", wt.DWORD),
            ("lpSecurityDescriptor", pvoid),
            ("bInheritHandle", wt.BOOL),
        ]

    class BASIC_LIMIT(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_longlong),
            ("PerJobUserTimeLimit", ctypes.c_longlong),
            ("LimitFlags", wt.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wt.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wt.DWORD),
            ("SchedulingClass", wt.DWORD),
        ]

    class IO_COUNTERS(ctypes.Structure):
        _fields_ = [
            (name, ctypes.c_ulonglong)
            for name in (
                "ReadOperationCount",
                "WriteOperationCount",
                "OtherOperationCount",
                "ReadTransferCount",
                "WriteTransferCount",
                "OtherTransferCount",
            )
        ]

    class EXTENDED_LIMIT(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", BASIC_LIMIT),
            ("IoInfo", IO_COUNTERS),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    class UI_RESTRICTIONS(ctypes.Structure):
        _fields_ = [("UIRestrictionsClass", wt.DWORD)]

    def bind(lib: Any, name: str, args: list[Any], res: Any) -> Any:
        fn = getattr(lib, name)
        fn.argtypes = args
        fn.restype = res
        return fn

    api = SimpleNamespace(
        PVOID=pvoid,
        HANDLE=wt.HANDLE,
        DWORD=wt.DWORD,
        SID_AND_ATTRIBUTES=SID_AND_ATTRIBUTES,
        SECURITY_CAPABILITIES=SECURITY_CAPABILITIES,
        STARTUPINFOEXW=STARTUPINFOEXW,
        PROCESS_INFORMATION=PROCESS_INFORMATION,
        SECURITY_ATTRIBUTES=SECURITY_ATTRIBUTES,
        EXTENDED_LIMIT=EXTENDED_LIMIT,
        BASIC_LIMIT=BASIC_LIMIT,
        UI_RESTRICTIONS=UI_RESTRICTIONS,
        CreateAppContainerProfile=bind(
            userenv,
            "CreateAppContainerProfile",
            [wt.LPCWSTR, wt.LPCWSTR, wt.LPCWSTR, pvoid, wt.DWORD, ctypes.POINTER(pvoid)],
            ctypes.c_long,
        ),
        DeleteAppContainerProfile=bind(
            userenv, "DeleteAppContainerProfile", [wt.LPCWSTR], ctypes.c_long
        ),
        GetAppContainerFolderPath=bind(
            userenv,
            "GetAppContainerFolderPath",
            [wt.LPCWSTR, ctypes.POINTER(wt.LPWSTR)],
            ctypes.c_long,
        ),
        ConvertSidToStringSidW=bind(
            advapi, "ConvertSidToStringSidW", [pvoid, ctypes.POINTER(wt.LPWSTR)], wt.BOOL
        ),
        ConvertStringSidToSidW=bind(
            advapi, "ConvertStringSidToSidW", [wt.LPCWSTR, ctypes.POINTER(pvoid)], wt.BOOL
        ),
        FreeSid=bind(advapi, "FreeSid", [pvoid], pvoid),
        LocalFree=bind(kernel, "LocalFree", [pvoid], pvoid),
        CoTaskMemFree=bind(ole, "CoTaskMemFree", [pvoid], None),
        InitializeProcThreadAttributeList=bind(
            kernel,
            "InitializeProcThreadAttributeList",
            [pvoid, wt.DWORD, wt.DWORD, ctypes.POINTER(ctypes.c_size_t)],
            wt.BOOL,
        ),
        UpdateProcThreadAttribute=bind(
            kernel,
            "UpdateProcThreadAttribute",
            [pvoid, wt.DWORD, ctypes.c_size_t, pvoid, ctypes.c_size_t, pvoid, pvoid],
            wt.BOOL,
        ),
        DeleteProcThreadAttributeList=bind(kernel, "DeleteProcThreadAttributeList", [pvoid], None),
        CreateProcessW=bind(
            kernel,
            "CreateProcessW",
            [
                wt.LPCWSTR,
                wt.LPWSTR,
                pvoid,
                pvoid,
                wt.BOOL,
                wt.DWORD,
                pvoid,
                wt.LPCWSTR,
                pvoid,
                ctypes.POINTER(PROCESS_INFORMATION),
            ],
            wt.BOOL,
        ),
        CreateFileW=bind(
            kernel,
            "CreateFileW",
            [wt.LPCWSTR, wt.DWORD, wt.DWORD, pvoid, wt.DWORD, wt.DWORD, wt.HANDLE],
            wt.HANDLE,
        ),
        CreateJobObjectW=bind(kernel, "CreateJobObjectW", [pvoid, wt.LPCWSTR], wt.HANDLE),
        SetInformationJobObject=bind(
            kernel, "SetInformationJobObject", [wt.HANDLE, ctypes.c_int, pvoid, wt.DWORD], wt.BOOL
        ),
        AssignProcessToJobObject=bind(
            kernel, "AssignProcessToJobObject", [wt.HANDLE, wt.HANDLE], wt.BOOL
        ),
        TerminateJobObject=bind(kernel, "TerminateJobObject", [wt.HANDLE, wt.UINT], wt.BOOL),
        TerminateProcess=bind(kernel, "TerminateProcess", [wt.HANDLE, wt.UINT], wt.BOOL),
        ResumeThread=bind(kernel, "ResumeThread", [wt.HANDLE], wt.DWORD),
        WaitForSingleObject=bind(kernel, "WaitForSingleObject", [wt.HANDLE, wt.DWORD], wt.DWORD),
        GetExitCodeProcess=bind(
            kernel, "GetExitCodeProcess", [wt.HANDLE, ctypes.POINTER(wt.DWORD)], wt.BOOL
        ),
        OpenProcess=bind(kernel, "OpenProcess", [wt.DWORD, wt.BOOL, wt.DWORD], wt.HANDLE),
        CloseHandle=bind(kernel, "CloseHandle", [wt.HANDLE], wt.BOOL),
        get_last_error=ctypes.get_last_error,
        byref=ctypes.byref,
        sizeof=ctypes.sizeof,
        cast=ctypes.cast,
        create_string_buffer=ctypes.create_string_buffer,
        create_unicode_buffer=ctypes.create_unicode_buffer,
        c_size_t=ctypes.c_size_t,
        c_int=ctypes.c_int,
        POINTER=ctypes.POINTER,
        wt=wt,
    )
    return api


# --- probing ----------------------------------------------------------------------------------------


@lru_cache(maxsize=1)
def probe() -> tuple[bool, str]:
    """Whether this host can create an AppContainer, and the reason when it cannot. Cached: a probe
    creates and deletes a profile, which is cheap but not free."""
    if sys.platform != "win32":
        return False, "not Windows"
    version = sys.getwindowsversion()
    if (version.major, version.minor) < (6, 2):
        return False, "AppContainer needs Windows 8 or later"
    name = _profile_name("probe")
    try:
        sid = _create_profile(name)
    except OSError as error:
        return False, str(error)
    api = _load()
    _delete_profile(name)
    api.FreeSid(sid)
    return True, ""


def select_provider(policy: SandboxPolicy) -> tuple[str | None, str | None, list[str]]:
    """Return (provider, refusal, degraded) for this policy on this host.

    provider is "appcontainer" when this run gets a container, else None. refusal is set when the
    run must not start. degraded lists what could not be applied, with the reason, as slugs.
    Off Windows there is nothing to choose and the answer is always (None, None, []).

    manual (the default): the policy's windows_provider is used exactly. "none" means no Windows
    containment, as before this change. "appcontainer" that cannot be created refuses the run.
    auto: AppContainer when this host can create one; otherwise the run goes on without it, and
    the degraded list says so.
    """
    if sys.platform != "win32":
        return None, None, []
    if policy.enforce_network:
        reason = (
            "network enforcement needs Linux, so this host cannot run it: AppContainer can deny all "
            "network or allow all of it, and cannot enforce a host allowlist"
        )
        return None, reason, []
    if policy.windows_isolation == "manual":
        if policy.windows_provider in (None, "none"):
            return None, None, ["windows_containment_off"]
        ok, why = probe()
        if ok:
            return "appcontainer", None, []
        return None, f"windows_provider=appcontainer, but this host cannot create one: {why}", []
    if probe()[0]:
        return "appcontainer", None, []
    return None, None, ["windows_containment_unavailable"]


# --- grants and the journal -------------------------------------------------------------------------


def journal_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()
    return Path(base) / "Organism" / "sandbox" / "grants"


def _icacls(args: Sequence[str]) -> tuple[int, str]:
    exe = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "icacls.exe")
    proc = subprocess.run([exe, *args], capture_output=True, text=True, timeout=120, check=False)
    return proc.returncode, proc.stdout + proc.stderr


def _pid_alive(pid: int) -> bool:
    api = _load()
    handle = api.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return bool(api.get_last_error() == ERROR_ACCESS_DENIED)
    try:
        code = api.DWORD()
        if not api.GetExitCodeProcess(handle, api.byref(code)):
            return True
        return bool(code.value == STILL_ACTIVE)
    finally:
        api.CloseHandle(handle)


class _Journal:
    """The ACEs one process has added, one file per process, so a crash leaves a record."""

    def __init__(self, pid: int) -> None:
        self.path = journal_dir() / f"grants-{pid}.json"
        self.entries: list[dict[str, str]] = []
        with contextlib.suppress(OSError, ValueError):
            self.entries = json.loads(self.path.read_text(encoding="utf-8"))

    def _save(self) -> None:
        if not self.entries:
            with contextlib.suppress(OSError):
                self.path.unlink()
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.entries), encoding="utf-8")
        os.replace(tmp, self.path)

    def grant(self, sid: str, path: str, rights: str) -> str | None:
        """Add an ACE for the container SID. Returns None on success, else the reason. Recorded
        before icacls runs, so a crash in between still leaves the entry to sweep."""
        target = str(Path(path).resolve())
        spec = f"(OI)(CI){rights}" if os.path.isdir(target) else rights
        entry = {"sid": sid, "path": target, "rights": spec}
        self.entries.append(entry)
        self._save()
        code, output = _icacls([target, "/grant", f"*{sid}:{spec}"])
        if code != 0:
            self.entries.remove(entry)
            self._save()
            return output.strip()[:300] or f"icacls exit {code}"
        return None

    def revoke_all(self) -> list[str]:
        """Remove every ACE recorded here. Returns the paths whose ACE could not be removed; those
        stay in the journal, so the next sweep tries again."""
        kept: list[str] = []
        for entry in list(reversed(self.entries)):
            code, _ = _icacls([entry["path"], "/remove", f"*{entry['sid']}"])
            if code == 0 or not os.path.exists(entry["path"]):
                self.entries.remove(entry)
            else:
                kept.append(entry["path"])
        self._save()
        return kept


def sweep_stale_grants() -> list[str]:
    """Remove the ACEs of runs whose process has exited. Returns the paths it cleaned."""
    cleaned: list[str] = []
    folder = journal_dir()
    if not folder.is_dir():
        return cleaned
    for journal_file in folder.glob("grants-*.json"):
        try:
            pid = int(journal_file.stem.split("-", 1)[1])
        except (IndexError, ValueError):
            continue
        if pid == os.getpid() or _pid_alive(pid):
            continue
        journal = _Journal(pid)
        before = [entry["path"] for entry in journal.entries]
        still = set(journal.revoke_all())
        cleaned.extend(path for path in before if path not in still)
    return cleaned


def _grant_all(journal: _Journal, sid: str, spec: ContainerSpec) -> str | None:
    for path in spec.read_paths:
        reason = journal.grant(sid, path, "RX")
        if reason is not None:
            return f"could not grant read on {path}: {reason}"
    for path in spec.write_paths:
        reason = journal.grant(sid, path, "M")
        if reason is not None:
            return f"could not grant write on {path}: {reason}"
    return None


# --- the run ----------------------------------------------------------------------------------------


def _create_profile(name: str) -> Any:
    api = _load()
    sid = api.PVOID()
    hr = api.CreateAppContainerProfile(name, name, name, None, 0, api.byref(sid))
    if hr != 0:
        raise OSError(f"CreateAppContainerProfile failed: hr=0x{hr & 0xFFFFFFFF:08x}")
    return sid


def _delete_profile(name: str) -> None:
    _load().DeleteAppContainerProfile(name)


def _sid_string(sid: Any) -> str:
    api = _load()
    text = api.wt.LPWSTR()
    if not api.ConvertSidToStringSidW(sid, api.byref(text)):
        raise OSError(api.get_last_error(), "ConvertSidToStringSidW")
    try:
        return str(text.value)
    finally:
        api.LocalFree(api.cast(text, api.PVOID))


def _profile_folder(sid_text: str) -> str:
    api = _load()
    path = api.wt.LPWSTR()
    hr = api.GetAppContainerFolderPath(sid_text, api.byref(path))
    if hr != 0:
        raise OSError(f"GetAppContainerFolderPath failed: hr=0x{hr & 0xFFFFFFFF:08x}")
    try:
        return str(path.value)
    finally:
        api.CoTaskMemFree(api.cast(path, api.PVOID))


def _inherit_file(api: SimpleNamespace, path: str, *, write: bool) -> int:
    security = api.SECURITY_ATTRIBUTES(api.sizeof(api.SECURITY_ATTRIBUTES), None, True)
    access = 0x40000000 if write else 0x80000000  # GENERIC_WRITE / GENERIC_READ
    share = 0x1 | 0x2  # FILE_SHARE_READ | FILE_SHARE_WRITE
    disposition = 2 if write else 3  # CREATE_ALWAYS / OPEN_EXISTING
    handle = api.CreateFileW(path, access, share, api.byref(security), disposition, 0, None)
    if handle in (None, 0, INVALID_HANDLE):
        raise OSError(api.get_last_error(), f"open {path}")
    return int(handle)


def _make_job(api: SimpleNamespace, spec: ContainerSpec, applied: list[str]) -> int:
    job = api.CreateJobObjectW(None, None)
    if not job:
        raise OSError(api.get_last_error(), "CreateJobObjectW")
    try:
        info = api.EXTENDED_LIMIT()
        flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if spec.memory_mb:
            info.ProcessMemoryLimit = int(spec.memory_mb) * MB
            flags |= 0x100  # JOB_OBJECT_LIMIT_PROCESS_MEMORY
            applied.append("job:memory")
        if spec.max_processes:
            info.BasicLimitInformation.ActiveProcessLimit = int(spec.max_processes)
            flags |= 0x8  # JOB_OBJECT_LIMIT_ACTIVE_PROCESS
            applied.append("job:active_processes")
        if spec.cpu_time_s:
            info.BasicLimitInformation.PerProcessUserTimeLimit = int(spec.cpu_time_s) * 10_000_000
            flags |= 0x2  # JOB_OBJECT_LIMIT_PROCESS_TIME, in 100 ns units
            applied.append("job:user_time")
        info.BasicLimitInformation.LimitFlags = flags
        if not api.SetInformationJobObject(
            job, 9, api.byref(info), api.sizeof(info)
        ):  # ExtendedLimit
            raise OSError(api.get_last_error(), "SetInformationJobObject(limits)")
        applied.append("job:kill_on_close")
        ui = api.UI_RESTRICTIONS(0xFF)  # every UI restriction the job object offers
        if not api.SetInformationJobObject(
            job, 4, api.byref(ui), api.sizeof(ui)
        ):  # BasicUIRestrictions
            raise OSError(api.get_last_error(), "SetInformationJobObject(ui)")
        applied.append("job:ui_restrictions")
    except BaseException:
        api.CloseHandle(job)
        raise
    return int(job)


def _read(path: str) -> bytes:
    try:
        with open(path, "rb") as handle:
            return handle.read()
    except OSError:
        return b""


def run_in_appcontainer(
    argv: Sequence[str],
    *,
    env: Mapping[str, str],
    cwd: str | None,
    input_bytes: bytes | None,
    spec: ContainerSpec,
    on_start: Callable[[int], None] | None = None,
) -> ContainerRun:
    """Run argv in a new AppContainer under a job object, and clean up after it.

    Raises OSError when the container itself cannot be set up. A grant that fails, or a child that
    cannot be placed in its job, comes back as `refused`: the child never runs unconfined.
    """
    api = _load()
    run = ContainerRun()
    sweep_stale_grants()
    name = _profile_name("run")
    try:
        sid = _create_profile(name)
    except OSError as error:
        run.refused = f"AppContainer could not be set up: {error}"
        return run
    journal = _Journal(os.getpid())
    handles: list[int] = []
    local_sids: list[Any] = []
    job: int | None = None
    proc: Any = None
    in_job = False
    caller_failed = False
    attr_buf: Any = None
    temp_dir: str | None = None
    started = time.perf_counter()
    try:
        sid_text = _sid_string(sid)
        folder = _profile_folder(sid_text)
        for sub in ("Local", "Roaming", "Temp"):
            os.makedirs(os.path.join(folder, sub), exist_ok=True)
        temp_dir = os.path.join(folder, "Temp", f"run-{uuid.uuid4().hex[:12]}")
        os.makedirs(temp_dir, exist_ok=True)

        refusal = _grant_all(journal, sid_text, spec)
        if refusal is not None:
            run.refused = refusal
            return run

        in_path = os.path.join(temp_dir, "stdin")
        out_path = os.path.join(temp_dir, "stdout")
        err_path = os.path.join(temp_dir, "stderr")
        with open(in_path, "wb") as fh:
            fh.write(input_bytes or b"")
        hin = _inherit_file(api, in_path, write=False)
        handles.append(hin)
        hout = _inherit_file(api, out_path, write=True)
        handles.append(hout)
        herr = _inherit_file(api, err_path, write=True)
        handles.append(herr)

        caps_array: Any = None
        if spec.allow_internet:
            internet_sid = api.PVOID()
            if not api.ConvertStringSidToSidW(INTERNET_CLIENT_SID, api.byref(internet_sid)):
                raise OSError(api.get_last_error(), "ConvertStringSidToSidW(internetClient)")
            local_sids.append(internet_sid)
            caps_array = (api.SID_AND_ATTRIBUTES * 1)(api.SID_AND_ATTRIBUTES(internet_sid, 0x4))
            caps = api.SECURITY_CAPABILITIES(sid, caps_array, 1, 0)
        else:
            caps = api.SECURITY_CAPABILITIES(sid, None, 0, 0)

        size = api.c_size_t(0)
        api.InitializeProcThreadAttributeList(None, 2, 0, api.byref(size))
        attr_buf = api.create_string_buffer(size.value)
        if not api.InitializeProcThreadAttributeList(attr_buf, 2, 0, api.byref(size)):
            raise OSError(api.get_last_error(), "InitializeProcThreadAttributeList")
        if not api.UpdateProcThreadAttribute(
            attr_buf, 0, 0x00020009, api.byref(caps), api.sizeof(caps), None, None
        ):  # PROC_THREAD_ATTRIBUTE_SECURITY_CAPABILITIES
            raise OSError(api.get_last_error(), "UpdateProcThreadAttribute(capabilities)")
        handle_list = (api.HANDLE * 3)(hin, hout, herr)
        if not api.UpdateProcThreadAttribute(
            attr_buf, 0, 0x00020002, handle_list, api.sizeof(handle_list), None, None
        ):  # PROC_THREAD_ATTRIBUTE_HANDLE_LIST: the child inherits only its three std handles
            raise OSError(api.get_last_error(), "UpdateProcThreadAttribute(handles)")

        child_env = profile_env(env, folder)
        block = "".join(
            f"{k}={v}\0" for k, v in sorted(child_env.items(), key=lambda kv: kv[0].upper())
        )
        env_buf = api.create_unicode_buffer(block + "\0", len(block) + 1)
        exe = shutil.which(str(argv[0]), path=child_env.get("PATH")) if argv else None

        info = api.STARTUPINFOEXW()
        info.StartupInfo.cb = api.sizeof(api.STARTUPINFOEXW)
        info.StartupInfo.dwFlags = 0x100  # STARTF_USESTDHANDLES
        info.StartupInfo.hStdInput = hin
        info.StartupInfo.hStdOutput = hout
        info.StartupInfo.hStdError = herr
        info.lpAttributeList = api.cast(attr_buf, api.PVOID)
        flags = (
            0x00080000 | 0x4 | 0x08000000 | 0x400
        )  # EXTENDED_STARTUPINFO, SUSPENDED, NO_WINDOW, UNICODE_ENV
        pi = api.PROCESS_INFORMATION()
        cmdline = api.create_unicode_buffer(subprocess.list2cmdline([str(a) for a in argv]))
        if not api.CreateProcessW(
            exe,
            cmdline,
            None,
            None,
            True,
            flags,
            api.cast(env_buf, api.PVOID),
            cwd or temp_dir,
            api.byref(info),
            api.byref(pi),
        ):
            run.spawn_error = api.get_last_error()
            return run
        proc = pi
        run.pid = int(pi.dwProcessId)

        job = _make_job(api, spec, run.applied)
        if not api.AssignProcessToJobObject(job, pi.hProcess):
            raise OSError(api.get_last_error(), "AssignProcessToJobObject")
        in_job = True
        api.ResumeThread(pi.hThread)
        api.CloseHandle(pi.hThread)
        if on_start is not None:
            try:
                on_start(run.pid)
            except BaseException:
                caller_failed = True  # the caller's error is theirs to see, not a refusal
                api.TerminateJobObject(job, 1)
                raise
        if api.WaitForSingleObject(pi.hProcess, int(spec.timeout_s * 1000)) == WAIT_TIMEOUT:
            run.timed_out = True
            api.TerminateJobObject(job, 1)
            api.WaitForSingleObject(pi.hProcess, 5000)
        code = api.DWORD()
        api.GetExitCodeProcess(pi.hProcess, api.byref(code))
        run.exit_code = int(code.value)
        for handle in handles:
            api.CloseHandle(handle)
        handles.clear()
        run.stdout = _read(out_path)
        run.stderr = _read(err_path)
    except OSError as error:
        if caller_failed:
            raise
        run.refused = f"AppContainer run could not be set up: {error}"
    finally:
        if proc is not None and not in_job:
            with contextlib.suppress(Exception):
                api.TerminateProcess(proc.hProcess, 1)  # never leave a suspended child behind
        for handle in handles:
            api.CloseHandle(handle)
        if job is not None:
            api.CloseHandle(job)  # KILL_ON_JOB_CLOSE ends anything the child left running
        if proc is not None:
            api.CloseHandle(proc.hProcess)
        if attr_buf is not None:
            api.DeleteProcThreadAttributeList(attr_buf)
        for still in journal.revoke_all():
            run.degraded.append(f"grant_not_revoked:{still}")
        _delete_profile(name)
        for local in local_sids:
            api.LocalFree(local)
        api.FreeSid(sid)
        if temp_dir is not None:
            shutil.rmtree(temp_dir, ignore_errors=True)
        run.duration_ms = (time.perf_counter() - started) * 1000.0
    return run
