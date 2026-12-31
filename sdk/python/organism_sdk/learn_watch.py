"""One NDJSON learning line shared with BrainBuilder and the game harness.

No GPU. ``note`` never raises. The file stays on the project data path or
``LUCI_LEARN_BUS``.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

MAX_BYTES = 262_144
_STEP = 0


def bus_path() -> Path:
    override = os.environ.get("LUCI_LEARN_BUS", "").strip()
    if override:
        return Path(override)
    shared = Path(r"Z:\Projects\BrainBuilder\data\learn_bus.ndjson")
    if shared.parent.is_dir():
        return shared
    return Path(__file__).resolve().parents[3] / "organism_data" / "learn_bus.ndjson"


def note(kind: str, step: int | None = None, reward: float | None = None) -> None:
    """Append one organism sample. Never raises."""
    global _STEP
    try:
        if step is None:
            _STEP += 1
            step = _STEP
        sample: dict[str, object] = {"src": "organism", "kind": kind, "step": int(step)}
        if reward is not None:
            sample["reward"] = float(reward)
        line = json.dumps(sample, separators=(",", ":"))
        path = bus_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.is_file() and path.stat().st_size > MAX_BYTES:
            kept = path.read_text(encoding="utf-8", errors="replace").splitlines()
            while len(kept) > 1 and sum(len(row) + 1 for row in kept) > MAX_BYTES // 2:
                kept.pop(0)
            path.write_text("\n".join(kept) + "\n", encoding="utf-8")
        with path.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")
    except Exception:
        return


def tail_lines(limit: int = 8) -> list[str]:
    path = bus_path()
    if limit <= 0 or not path.is_file():
        return []
    lines = [line for line in path.read_text(encoding="utf-8", errors="replace").splitlines() if line]
    return lines[-limit:]


def watch_text(limit: int = 8) -> str:
    lines = tail_lines(limit)
    if not lines:
        return "No learning samples yet."
    shown: list[str] = []
    for line in lines:
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            shown.append(line)
            continue
        shown.append(
            f"{value.get('src')} {value.get('kind')} step {value.get('step')} reward {value.get('reward')}"
        )
    return "\n".join(shown)
