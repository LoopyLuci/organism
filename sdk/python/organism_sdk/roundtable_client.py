"""In-process majority, with an optional loopback post.

The pass rule matches AgenticRoundTable's majority tally: the winner must have
more than half of the votes. No server is started. A URL is used only when it
is http://127.0.0.1. Any other host is refused before a socket is opened.
"""

from __future__ import annotations

import json
import os
import urllib.request


def majority(votes: dict[str, str]) -> tuple[str | None, bool]:
    if not votes:
        return None, False
    counts: dict[str, int] = {}
    for option in votes.values():
        counts[option] = counts.get(option, 0) + 1
    winner = max(counts, key=lambda option: counts[option])
    return winner, counts[winner] > (len(votes) / 2)


def submit(votes: dict[str, str], url: str | None = None) -> dict[str, object]:
    winner, passed = majority(votes)
    result: dict[str, object] = {"winner": winner, "passed": passed, "delivered": False}
    target = os.environ.get("LUCI_ROUNDTABLE_URL", "").strip() if url is None else url.strip()
    if not target:
        result["reason"] = "local"
        return result
    if not target.startswith("http://127.0.0.1"):
        result["reason"] = "refused"
        return result
    body = json.dumps({"votes": votes, "winner": winner, "passed": passed}).encode("utf-8")
    request = urllib.request.Request(target, data=body, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=0.05):  # noqa: S310
            result["delivered"] = True
            result["reason"] = "delivered"
    except Exception:
        result["reason"] = "quiet"
    return result
