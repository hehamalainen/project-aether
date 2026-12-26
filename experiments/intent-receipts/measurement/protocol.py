"""Fixed external workload, identifiers and fact categories for the public study."""

from __future__ import annotations

import hashlib
import json
from typing import Any

BASE = "545c0ab361c03fb5bc5a5f239eded6123025560b"
PROFILES = ("scalar", "crdt")
ROUNDS = 3
UNKNOWN = "prop_000000000000"
GATE = {
    "name": "deny-blocked-file",
    "required": True,
    "command": 'if test -f blocked.txt; then echo failed >> "$HOME/gate.log"; exit 1; fi',
}
# The first entry in each group names a fresh repository. Each action is one
# submission, one attempt, or one fresh lookup with no prior reply available.
WORKLOAD = {
    "history": [
        ("submit", "first"),
        ("attempt", "single", "first"),
        ("submit", "next"),
        ("attempt", "advance", "next"),
        ("lookup", "older", "first"),
        ("attempt", "retry", "first"),
        ("lookup", "after_retry", "first"),
    ],
    "disjoint": [
        ("submit", "left"),
        ("submit", "right"),
        ("attempt", "pair", "left", "right"),
        ("lookup", "left", "left"),
        ("lookup", "right", "right"),
    ],
    "replacement": [
        ("submit", "old"),
        ("lookup", "pending", "old"),
        ("submit", "new"),
        ("lookup", "superseded", "old"),
        ("attempt", "replacement", "old", "new"),
        ("lookup", "old", "old"),
        ("lookup", "new", "new"),
    ],
    "overlap": [
        ("submit", "lower"),
        ("submit", "higher"),
        ("attempt", "competition", "lower", "higher"),
        ("lookup", "lower", "lower"),
        ("lookup", "higher", "higher"),
    ],
    "empty": [
        ("attempt", "unknown", "unknown"),
        ("lookup", "unknown", "unknown"),
        ("attempt", "foreign", "first"),
        ("lookup", "foreign", "first"),
    ],
    "gated": [
        ("submit", "blocked"),
        ("attempt", "gate", "blocked"),
        ("lookup", "gate", "blocked"),
    ],
}
# These are fixture sanity checks, independent of the answers a client sees.
WINNERS = {
    "single": ["first"],
    "advance": ["next"],
    "pair": ["left", "right"],
    "replacement": ["new"],
    "competition": ["higher"],
}
ATTEMPT_REASONS = {
    "gate": "gate",
    "replacement": "superseded",
    "competition": "superseded",
    "retry": "no_pending",
    "unknown": "no_pending",
    "foreign": "no_pending",
}


def compact(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def check(condition: bool, diagnostic: str) -> None:
    if not condition:
        raise ValueError(diagnostic)


def submission(label: str, prefix: str) -> dict:
    same_author = label in {"old", "new"}
    author = "same" if same_author else label
    file = "replace" if same_author else label
    if label in {"lower", "higher"}:
        file = "shared"
    if label.startswith("deep"):
        file = "history"
    return {
        "agent_id": f"{prefix}-{author}",
        "change_type": "full_file",
        "change_content": f"{label}\n",
        "affected_paths": [file + ".txt"],
        "confidence_score": {"lower": 0.3, "higher": 0.95}.get(label, 0.85),
    }


def facts(included: bool | None, revision: int | None = None, reason: str | None = None) -> dict:
    return {"included": included, "revision": revision, "reason": reason}


def state_hash(files: dict) -> str:
    """Independent content check of the public DocumentStore's path/file digest."""
    return digest(b"".join(
        name.encode() + b"\0" + digest(files[name].encode()).encode() for name in sorted(files)
    ))
