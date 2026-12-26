"""GET client for proposal receipts. Promotion requests use the frozen client."""

from __future__ import annotations

import json
import re
from pathlib import Path

import reference
from protocol import digest, facts

attempt = reference.attempt
evidence = reference.evidence


def object_body(reply: dict) -> dict:
    try:
        body = json.loads(reply["body"])
    except (ValueError, KeyError, TypeError):
        return {}
    return body if isinstance(body, dict) else {}


def lookup(send, root: str, target: str) -> list[dict]:
    """Record the literal answer and independent, separately billed observations."""
    route = f"{root}/proposals/{target}/receipt"
    short = send(route)
    # These are measurement controls. Never follow a server-supplied URL.
    direct = send(route + "/evidence")
    observations = {
        "reference_sha256": digest(Path(reference.__file__).read_bytes()),
        "lists": reference.lookup(send, root, target),
        "direct": direct,
    }
    # The made_it_in family also supports a single expanded representation.
    if short["status"] == 200 and "made_it_in" in object_body(short):
        observations["expanded"] = send(route + "?include_evidence=true")
    return [{**short, "observations": observations}]


def decode(reply: dict, target: str) -> dict:
    """Decode only this HTTP response. No access to control calls or the oracle."""
    if reply["status"] == 404:
        return facts(None, reason="unknown")
    if reply["status"] != 200:
        return facts(None, reason="unsupported")
    body = object_body(reply)
    parts = reply["path"].split("/")
    if (len(parts) != 7 or body.get("proposal_id") != target
            or body.get("repo_id") != parts[3]):
        return facts(None, reason="wrong_subject")
    status = str(body.get("proposal_status", body.get("status", ""))).lower()
    revision = body.get("revision")
    if "promoted" in body or "made_it_in" in body:
        included = body.get("made_it_in", body.get("promoted"))
        if isinstance(revision, dict):
            sequence = revision.get("head_sequence", revision.get("sequence"))
        else:
            sequence = None
    else:
        outcome = body.get("outcome")
        included = {"promoted": True, "pending": False, "not_promoted": False}.get(outcome)
        sequence = body.get("head_sequence")
        if outcome == "pending":
            status = "pending"
        elif outcome == "not_promoted":
            match = re.search(r"\bstatus is (\w+)\b", str(body.get("reason", "")), re.I)
            status = match.group(1).lower() if match else ""
    if included is True:
        return facts(True, sequence)
    if included is False:
        return facts(False, sequence, status or "excluded")
    return facts(None, reason="unresolved")


def read(kind: str, target: str, visible: list[dict]) -> dict:
    if kind == "attempt":
        return reference.read(kind, target, visible)
    # Strip the observation metadata so the reader cannot see optional evidence.
    return decode({k: visible[0][k] for k in ("body", "path", "status")}, target)
