"""Public HTTP client and deterministic fact reader. No database or scenario input."""

from __future__ import annotations

import json

from protocol import facts


def attempt(send, root: str, ids: list[str]) -> tuple[dict, list[dict]]:
    reply = send(root + "/promotions", {"proposal_ids": ids})
    return reply, [reply]


def lookup(send, root: str, target: str) -> list[dict]:
    history = send(root + "/promotions")
    rows = json.loads(history["body"])["promotions"]
    if any(target in json.loads(row["included_proposals"]) for row in rows):
        return [history]
    return [history, send(root + "/proposals")]


def read(kind: str, target: str, visible: list[dict]) -> dict:
    if kind == "attempt":
        obj = json.loads(visible[0]["body"])
        if obj["success"] and target in obj["included_proposals"]:
            return facts(True, obj["new_head_sequence"])
        if target not in obj["excluded_proposals"]:
            return facts(None)
        message = obj["message"].lower()
        reason = "excluded"
        if "no pending" in message:
            reason = "no_pending"
        elif "required gates failed" in message:
            reason = "gate"
        elif "400 bad request" in message:
            reason = "bad_request"
        return facts(False, reason=reason)
    for row in json.loads(visible[0]["body"])["promotions"]:
        if target in json.loads(row["included_proposals"]):
            return facts(True, row["to_head_sequence"])
    for row in json.loads(visible[1]["body"])["proposals"]:
        if row["id"] == target:
            status = row["status"].lower()
            return facts(True) if status == "promoted" else facts(False, reason=status)
    # A missing row on a bounded list is inconclusive.
    return facts(None, reason="unknown")


def evidence(send, root: str, reply: dict) -> list[dict]:
    """The full immediate response is already available in the default view."""
    return [reply]
