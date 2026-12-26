"""Recompute token counts, recoverable facts and state comparisons without a server."""

from __future__ import annotations

import argparse
import gzip
import importlib
import json
import os
import statistics
import tempfile
from collections import defaultdict
from pathlib import Path

import tiktoken

from protocol import (
    ATTEMPT_REASONS, BASE, PROFILES, ROUNDS, UNKNOWN, WINNERS, WORKLOAD,
    check, compact, digest, facts, state_hash, submission,
)


def encoding():
    # Require the pinned vocabulary locally. The replay itself should work offline.
    cache = Path(os.environ.get("TIKTOKEN_CACHE_DIR", Path(tempfile.gettempdir()) / "data-gym-cache"))
    ranks = cache / "fb374d419588a4632f3f557e76b4b70aebbca790"
    expected = "446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d"
    check(ranks.is_file() and digest(ranks.read_bytes()) == expected,
          "Populate the o200k_base cache as described in README.md")
    return tiktoken.get_encoding("o200k_base")


def score(actual: dict, expected: dict) -> dict:
    check(set(actual) == set(facts(None)), "reader schema")
    decision = actual["included"] is expected["included"]
    reason = actual["reason"]
    correct_reason = reason == expected["reason"]
    revision = actual["revision"]
    correct_revision = revision == expected["revision"] and type(revision) is type(expected["revision"])
    return {
        "complete": decision and correct_reason and correct_revision,
        "decision": decision,
        "revision": correct_revision if expected["included"] is True else None,
        "reason": correct_reason if expected["included"] is not True else None,
        "false_success": actual["included"] is True and expected["included"] is not True,
        "wrong_revision": revision is not None and not correct_revision,
        "uncertain": actual["included"] is None,
        "unsupported_reason": not correct_reason and reason not in
            (None, "unknown", "bad_request", "excluded", "rejected"),
    }


def validate_state(state: dict, reverse: dict, profile: str) -> dict:
    versions = state["versions"]
    n = len(versions)
    check(state["crdt"] is (profile == "crdt"), "wrong handler")
    check(state["sequence"] == n and state["counts"] == [n, n, n], "broken head linkage")
    check(state["head"] == (versions[-1]["head"] if n else None), "wrong current head")
    status = {reverse[pid]: s.lower() for pid, s in state["proposals"]}
    expected_files = {}
    seen = set()
    normalized = []
    for i, v in enumerate(versions, 1):
        check((v["parent"], v["sequence"]) == (i - 1, i), "broken revision sequence")
        included = sorted(reverse[x] for x in v["included"])
        excluded = sorted(reverse[x] for x in v["excluded"])
        check(not seen.intersection(included) and not set(included).intersection(excluded),
              "duplicate or contradictory membership")
        for label in included:
            item = submission(label, "oracle")
            expected_files[item["affected_paths"][0]] = item["change_content"]
            seen.add(label)
        check(v["files"] == expected_files, f"snapshot contents at {i}")
        check(state_hash(v["files"]) == v["hash"], f"snapshot hash at {i}")
        normalized.append({
            "included": included, "excluded": excluded, "hash": v["hash"],
            "score": v["score"], "policy": v["policy"],
            "evidence_keys": sorted(v["evidence"]),
        })
    check(seen == {k for k, s in status.items() if s == "promoted"}, "membership/status mismatch")
    return {"versions": normalized, "status": status, "gates": state["gates"],
            "events": sorted([reverse[pid], t, why] for pid, t, why in state["events"])}


def check_history(event: dict) -> None:
    history = event["history"]
    check(history["status"] == 200, "history unavailable")
    rows = json.loads(history["body"])["promotions"]
    db = event["state"]["versions"]
    check(len(rows) == len(db), "history count")
    for row, version in zip(rows, reversed(db), strict=True):
        check(row["id"] == version["promotion"] and row["to_head_id"] == version["head"]
              and row["to_head_sequence"] == version["sequence"]
              and json.loads(row["included_proposals"]) == version["included"]
              and json.loads(row["excluded_proposals"]) == version["excluded"]
              and json.loads(row["evidence"]) == version["evidence"], "history or evidence mismatch")


def evidence_visible(event: dict) -> bool:
    """Check for a full response or a matching stored row in the user-facing path."""
    committed = bool(winners_for(event))
    latest = event["state"]["versions"][-1] if committed else None
    for output in event["full"]:
        try:
            body = json.loads(output["body"])
        except (json.JSONDecodeError, KeyError):
            continue
        if not isinstance(body, dict):
            continue
        if latest:
            for row in body.get("promotions", [body]):
                evidence = row.get("evidence")
                if isinstance(evidence, str):
                    evidence = json.loads(evidence)
                if row.get("id") == latest["promotion"] and evidence == latest["evidence"]:
                    return True
        if not {"promotion_id", "success", "message", "included_proposals",
                "excluded_proposals", "new_head_id", "new_head_sequence",
                "final_score", "evidence"}.issubset(body):
            continue
        if not isinstance(body["evidence"], dict) or body["success"] is not committed:
            continue
        if not committed:
            return True
        if (body["promotion_id"] == latest["promotion"]
                and body["new_head_id"] == latest["head"]
                and body["new_head_sequence"] == latest["sequence"]
                and "_timings_ms" in body["evidence"]
                and body["evidence"].items() <= latest["evidence"].items()):
            return True
    return False


def winners_for(event: dict) -> list[str]:
    """Preserve the original prediction and flag the baseline exception.

    The untouched public server's CRDT handler checks that *all* requested
    proposals remain pending. A superseded ID causes a conflict before commit.
    This exception is fixed for all captures and checked against independent SQL.
    """
    if event["label"] == "replacement" and event["state"]["crdt"]:
        return []
    return WINNERS.get(event["label"], [])


def expected_answer(event: dict, target: str, state: dict) -> dict:
    if event["kind"] == "attempt":
        if target in winners_for(event):
            return facts(True, len(state["versions"]))
        if event["label"] == "replacement" and target == "new":
            return facts(False, reason="conflict")
        return facts(False, reason=ATTEMPT_REASONS[event["label"]])
    for seq, version in enumerate(state["versions"], 1):
        if target in version["included"]:
            return facts(True, seq)
    status = state["status"].get(target)
    return facts(False, reason=status) if status else facts(None, reason="unknown")


def summarize(rows: list[dict]) -> dict:
    totals = defaultdict(list)
    for row in rows:
        totals[(row["profile"], row["round"], row["kind"])].append(row)
    summary = []
    for (profile, index, kind), group in totals.items():
        scores = [answer["score"] for r in group for answer in r["answers"]]
        summary.append({
            "profile": profile, "round": index, "kind": kind, "cases": len(group),
            "questions": len(scores),
            "full_responses": sum(r.get("full_response", False) for r in group),
            "durable_promotions": sum(r.get("durable_promotion", False) for r in group),
            "fixture_prediction_misses": sum(r.get("fixture_prediction_matched") is False
                                               for r in group),
            **{key: sum(r[key] for r in group) for key in
               ("visible_tokens", "filtered_tokens", "submission_tokens", "evidence_extra_tokens")},
            **{key: sum(x[key] is True for x in scores) for key in scores[0]},
            "revision_questions": sum(x["revision"] is not None for x in scores),
            "reason_questions": sum(x["reason"] is not None for x in scores),
        })
    ranges = {}
    for profile in PROFILES:
        for kind in ("attempt", "lookup"):
            group = [r for r in summary if (r["profile"], r["kind"]) == (profile, kind)]
            counts = [r["visible_tokens"] for r in group]
            ranges[f"{profile}_{kind}"] = [min(counts), statistics.median(counts), max(counts)]
    grouped = {}
    for kind in ("attempt", "lookup", "deep"):
        selected = [r for r in summary if r["kind"] == kind]
        if selected:
            grouped[kind] = {
                key: sum(r[key] for r in selected)
                for key, value in selected[0].items() if type(value) is int and key != "round"
            }
    return {"totals": summary, "visible_min_median_max": ranges, "by_workflow": grouped}


def audit(path: Path, enc) -> dict:
    archive = path.read_bytes()
    trace = json.loads(gzip.decompress(archive))
    meta = trace["metadata"]
    check(meta["reference_commit"] == BASE, "wrong reference")
    check(meta["client"] in {"reference", "candidate"}, "unexpected adapter")
    client = importlib.import_module(meta["client"])
    for name in ("PROTOCOL.md", "protocol.py", "collect.py", "local.py", meta["client"] + ".py"):
        check(meta["files"][name] == digest((Path(__file__).parent / name).read_bytes()),
              f"capture source differs from {name}")
    rounds = [1] if meta["smoke"] else range(1, ROUNDS + 1)
    expected_runs = [(p, i) for i in rounds for p in PROFILES]
    if not meta["smoke"]:
        expected_runs.append(("scalar", 0))
    check([(r["profile"], r["round"]) for r in trace["runs"]] == expected_runs, "wrong run set")
    rows, decisions = [], []
    gate_count = 0

    def tokens(text: str) -> int:
        return len(enc.encode_ordinary(text))

    for run in trace["runs"]:
        profile, index, ids = run["profile"], run["round"], run["ids"]
        reverse = {v: k for k, v in ids.items()}
        check(ids["unknown"] == UNKNOWN and len(reverse) == len(ids), "invalid proposal IDs")
        deep = index == 0
        origin = None
        check(set(run["repos"]) == ({"deep"} if deep else set(WORKLOAD)), "missing repository")
        for name in (["deep"] if deep else WORKLOAD):
            repo = run["repos"][name]
            events = repo["events"]
            actions = WORKLOAD.get(name)
            if deep:
                labels = [f"deep{n:03}" for n in range(101)]
                actions = [step for x in labels for step in (("submit", x), ("attempt", x, x))]
                actions.append(("lookup", "beyond_window", "deep000"))
            check([(e["kind"], e["label"], *e["targets"]) for e in events] == actions,
                  f"workload differs in {name}")
            prefix = f"{profile}-{index}-{name}"
            create = repo["create"]
            check(create["request"] == {"name": prefix} and create["path"] == "/v1/repos",
                  "unexpected repo setup")
            root = "/v1/repos/" + json.loads(create["body"])["id"]
            sequence = 0
            submitted = 0
            for event in events:
                kind, label = event["kind"], event["label"]
                if kind == "submit":
                    reply = event["reply"]
                    check(reply["request"] == submission(label, prefix)
                          and reply["path"] == root + "/proposals" and reply["status"] == 201,
                          "input differs")
                    check(json.loads(reply["body"])["proposal_id"] == ids[label], "invalid ID map")
                    submitted += tokens(reply["body"])
                    continue
                if kind == "attempt":
                    reply = event["reply"]
                    check(reply["request"]["proposal_ids"] == [ids[t] for t in event["targets"]],
                          "promotion inputs differ")
                    if deep:
                        check(reply["status"] == 200, "deep setup failed")
                        continue
                    check_history(event)
                raw = event["state"]
                check(digest(compact(raw).encode()) == event["after_read_sha256"],
                      "read changed observed state")
                state = validate_state(raw, reverse, profile)
                if deep:
                    check([v["included"] for v in state["versions"]] == [[x] for x in labels],
                          "wrong deep history")
                elif kind == "attempt":
                    winners = winners_for(event)
                    if winners != WINNERS.get(label, []):
                        check(reply["status"] == 409 and state["status"] ==
                              {"old": "superseded", "new": "pending"},
                              "unexpected outcome for CRDT replacement")
                    if winners:
                        sequence += 1
                        check(len(state["versions"]) == sequence, "expected promotion missing")
                        last = state["versions"][-1]
                        check(last["included"] == winners, "unexpected winner")
                        check(last["excluded"] == sorted(set(event["targets"]) - set(winners)),
                              "unexpected exclusions")
                    check(len(state["versions"]) == sequence, "decision changed")
                    if label == "gate":
                        check(raw["gate_failures"] > gate_count, "gate did not execute")
                        gate_count = raw["gate_failures"]
                if name == "history":
                    origin = raw
                if label == "foreign":
                    check(event["origin"] == origin, "foreign repository changed")
                visible = event["visible"]
                if meta["client"] == "reference":
                    if kind == "attempt":
                        check(reply["path"] == root + "/promotions" and visible == [reply]
                              and event["full"] == [reply], "reference attempt view differs")
                    else:
                        check([r["path"] for r in visible] ==
                              [root + "/promotions", root + "/proposals"][:len(visible)]
                              and all(r["request"] is None for r in visible),
                              "reference lookup view differs")
                answers = []
                projection = []
                for target in event["targets"]:
                    pid = ids[target]
                    answer = client.read(kind, pid, visible)
                    truth = expected_answer(event, target, state)
                    answers.append({"target": target, "observed": answer, "oracle": truth,
                                    "score": score(answer, truth)})
                    projection.append({"id": pid, **{k: v for k, v in answer.items() if v is not None}})
                extra = [x for x in event.get("full", []) if x not in visible]
                statuses = [x["status"] for x in visible]
                row = {
                    "profile": profile, "round": index, "case": label,
                    "kind": "deep" if deep else kind, "statuses": statuses,
                    "visible_bytes": sum(len(x["body"].encode()) for x in visible),
                    "visible_tokens": sum(tokens(x["body"]) for x in visible),
                    "filtered_tokens": tokens(compact(projection)),
                    "submission_tokens": submitted if kind == "attempt" else 0,
                    "evidence_extra_tokens": sum(tokens(x["body"]) for x in extra),
                    "answers": answers,
                }
                if kind == "attempt":
                    submitted = 0
                    row["durable_promotion"] = bool(winners)
                    row["fixture_prediction_matched"] = winners == WINNERS.get(label, [])
                    row["full_response"] = evidence_visible(event)
                rows.append(row)
                decisions.append([profile, index, kind, label,
                                  event["reply"]["status"] if kind == "attempt" else None, state])
    return {"archive_sha256": digest(archive), "client": meta["client"], "smoke": meta["smoke"],
            "tiktoken": tiktoken.__version__, "encoding": enc.name,
            "server_sha256": meta["server_sha256"],
            "state_sha256": digest(compact(decisions).encode()),
            "cases": rows, **summarize(rows)}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("captures", nargs="+", type=Path, help="reference followed by any comparison arms")
    p.add_argument("--out", type=Path, help="optional JSON file of per-case results")
    p.add_argument("--strict-predictions", action="store_true",
                   help="also fail on the original replacement prediction, including the reference")
    args = p.parse_args()
    enc = encoding()
    reports = [audit(path, enc) for path in args.captures]
    for result in reports:
        print(result["client"], result["archive_sha256"][:12], result["state_sha256"][:12])
        misses = result["by_workflow"]["attempt"]["fixture_prediction_misses"]
        if misses:
            print(f"  {misses} CRDT replacements contradicted the original winner prediction."
                  " See BASELINE.md.")
        for total in result["totals"]:
            print("  {profile} {round} {kind}: {visible_tokens} visible tokens,"
                  " {filtered_tokens} filtered, {submission_tokens} submission,"
                  " {evidence_extra_tokens} extra for evidence,"
                  " {complete}/{questions} complete, {false_success} false successes".format(**total))
    if args.out:
        check(args.out.resolve() not in [f.resolve() for f in args.captures], "output is an input")
        args.out.write_text(json.dumps(reports, indent=2, sort_keys=True) + "\n")
    if args.strict_predictions:
        check(not any(r["by_workflow"]["attempt"]["fixture_prediction_misses"] for r in reports),
              "original winner prediction failed")
    check(len({result["state_sha256"] for result in reports}) == 1,
          "The normalized outcomes differ. Inspect the transcripts.")


if __name__ == "__main__":
    main()
