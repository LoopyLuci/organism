"""The organism learning watch writes one loopback-free NDJSON line."""

from __future__ import annotations

import json
import os
from pathlib import Path

from organism_sdk import learn_watch


def test_note_appends_one_line(tmp_path: Path, monkeypatch) -> None:
    path = tmp_path / "learn_bus.ndjson"
    monkeypatch.setenv("LUCI_LEARN_BUS", str(path))
    learn_watch.note("promotion_gate", step=4, reward=1.0)
    line = path.read_text(encoding="utf-8").strip()
    sample = json.loads(line)
    assert sample["src"] == "organism"
    assert sample["kind"] == "promotion_gate"
    assert sample["step"] == 4
    assert sample["reward"] == 1.0
    assert "promotion_gate" in learn_watch.watch_text()
    os.environ.pop("LUCI_LEARN_BUS", None)
