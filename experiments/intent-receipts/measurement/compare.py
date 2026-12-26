"""Audit captured arms and compare GET replies to the same-build list client."""

from __future__ import annotations

import argparse
import gzip
import json
from collections import Counter
from pathlib import Path

import audit
import candidate
import reference
from protocol import check, compact, digest


def parsed(value):
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return None
    return value


def rows(body: dict) -> list[dict]:
    found = [body.get(key) for key in ("promotion", "landing_promotion")]
    for key in ("promotions", "excluding_promotions", "related_promotions"):
        found.extend(body.get(key) or [])
    return [row for row in found if isinstance(row, dict)]


def matches(row: dict, version: dict, repo: str) -> bool:
    return (
        row.get("repo_id", repo) == repo
        and row.get("id", row.get("promotion_id")) == version["promotion"]
        and row.get("to_head_id") == version["head"]
        and row.get("to_head_sequence") == version["sequence"]
        and parsed(row.get("included_proposals")) == version["included"]
        and parsed(row.get("excluded_proposals")) == version["excluded"]
        and parsed(row.get("evidence")) == version["evidence"]
    )


def bundle_ok(body: dict, versions: list, repo: str, target: str, status: str | None) -> bool:
    prop = body.get("proposal") or {}
    return (
        status is not None
        and prop.get("repo_id") == repo and prop.get("id") == target
        and prop.get("status") == status
        and all(any(matches(row, v, repo) for row in rows(body)) for v in versions)
    )


def lookup_evidence(reply: dict, state: dict, repo: str, pid: str, count) -> dict:
    """Track what a receipt links, what the direct route serves, and legacy access."""
    obs = reply["observations"]
    direct = obs["direct"]
    expanded = obs.get("expanded")
    short = candidate.object_body(reply)
    detail = candidate.object_body(direct)
    inline = candidate.object_body(expanded) if expanded else {}
    expanded_detail = inline.get("full_evidence") or inline.get("evidence") or {}
    if not isinstance(expanded_detail, dict):
        expanded_detail = {}
    versions = [v for v in state["versions"] if pid in v["included"] + v["excluded"]]
    history = obs["lists"][0]
    status = dict(state["proposals"]).get(pid)
    direct_ok = direct["status"] == 200 and bundle_ok(detail, versions, repo, pid, status)
    expanded_ok = bool(expanded and expanded["status"] == 200
                       and bundle_ok(expanded_detail, versions, repo, pid, status))
    inline_ok = bool(versions) and all(
        any(matches(row, v, repo) for row in rows(short)) for v in versions
    )
    history_ok = bool(versions) and all(
        any(matches(row, v, repo) for row in rows(candidate.object_body(history))) for v in versions
    )
    ref = short.get("evidence")
    link = short.get("evidence_url") or (ref.get("evidence_url") if isinstance(ref, dict) else None)
    if status is None:
        access = "missing_subject" if direct["status"] == 404 else "unexpected_subject_response"
        extra = None
    elif link == direct["path"]:
        access = "direct" if direct_ok else "direct_incomplete"
        extra = count(direct["body"])
    elif expanded and link == expanded["path"]:
        access = "expanded" if expanded_ok else "expanded_incomplete"
        extra = count(expanded["body"])
    elif link is not None:
        access, extra = "unrecognized_link", None
    elif inline_ok:
        access, extra = "inline", 0
    elif isinstance(ref, list) and ref:
        linked = {v["promotion"] for v in versions if pid in v["included"]}
        access = "history" if history_ok and linked == set(ref) else "history_miss"
        extra = count(history["body"])
    else:
        access, extra = "unlinked", None
    gate_records = list(detail.get("gate_results") or [])
    for attempt in detail.get("attempt_outcomes") or []:
        gate_records.extend(attempt.get("gate_results") or [])
    return {
        "access": access, "extra_tokens": extra,
        "direct_http": direct["status"], "direct_tokens": count(direct["body"]),
        "direct_complete_for_visible_records": direct_ok,
        "expanded_tokens": count(expanded["body"]) if expanded else None,
        "expanded_complete_for_visible_records": expanded_ok if expanded else None,
        "same_expanded_facts": (
            candidate.decode(expanded, pid) == candidate.decode(reply, pid) if expanded else None
        ),
        "related_promotions": len(versions), "inline_promotion_evidence": inline_ok,
        "legacy_list_has_promotion_evidence": history_ok,
        "legacy_list_tokens": count(history["body"]),
        "failed_gate_record": any(
            g.get("gate_name") == "deny-blocked-file" and g.get("status") == "FAIL"
            and g.get("exit_code") == 1 for g in gate_records
        ),
    }


def integrity(reply: dict, state: dict, pid: str, expected: dict) -> dict:
    obj = candidate.object_body(reply)
    version = next((v for v in state["versions"] if pid in v["included"]), None)
    status = dict(state["proposals"]).get(pid)
    revision = obj.get("revision")
    head = revision if isinstance(revision, str) else None
    rev = revision if isinstance(revision, dict) else {}
    head = rev.get("head_id", head)
    current = rev.get("is_current_head", rev.get("is_canonical_head"))
    promotion = rev.get("promotion_id", obj.get("promotion_id"))
    reported = obj.get("proposal_status", obj.get("status"))
    reason = obj.get("reason")
    text = compact(reason).lower()
    claim = obj.get("promoted") is True or obj.get("made_it_in") is True or obj.get("outcome") == "promoted"
    return {
        "potential_false_success": claim and expected["included"] is not True,
        "status_mismatch": reported is not None and reported != status,
        "revision_id_mismatch": head is not None and (not version or head != version["head"]),
        "promotion_id_mismatch": (
            promotion is not None and (not version or promotion != version["promotion"])
        ),
        "current_head_mismatch": (
            current is not None and (not version or current is not (state["head"] == version["head"]))
        ),
        "current_head_reported": current is not None,
        "gate_explanation": "gate" in text and "fail" in text,
        "names_gate": "deny-blocked-file" in text,
        "reason_code": reason.get("code") if isinstance(reason, dict) else None,
    }


def classify(observed: dict, score: dict, checks: dict, status: int) -> str:
    if checks.get("potential_false_success") or score["false_success"]:
        return "false_success"
    if observed["reason"] == "wrong_subject":
        return "wrong_subject"
    if any(v for k, v in checks.items() if k.endswith("_mismatch")):
        return "inconsistent"
    if status in {405, 501}:
        return "unsupported"
    if status == 404 and not score["complete"]:
        return "missing_existing_subject"
    if status >= 500:
        return "server_error"
    if observed["reason"] == "unsupported":
        return "unsupported"
    if score["uncertain"]:
        return "scoped_unknown" if score["complete"] else "unanswered"
    if score["wrong_revision"]:
        return "wrong_revision"
    if not score["decision"]:
        return "wrong_decision"
    if not score["complete"]:
        return "incomplete"
    return "correct"


def verify_controls(obs: dict, route: str, root: str, target: str) -> None:
    check(obs["reference_sha256"] == digest(Path(reference.__file__).read_bytes()),
          "control client drift")
    control = obs["lists"]
    paths = [root + "/promotions"]
    records = candidate.object_body(control[0])["promotions"]
    if not any(target in parsed(r["included_proposals"]) for r in records):
        paths.append(root + "/proposals")
    check([x["path"] for x in control] == paths, "changed list control")
    check(obs["direct"]["path"] == route + "/evidence", "incorrect evidence path")
    probes = [*control, obs["direct"]]
    if "expanded" in obs:
        check(obs["expanded"]["path"] == route + "?include_evidence=true", "expanded path")
        probes.append(obs["expanded"])
    check(all(r["request"] is None for r in probes), "unexpected diagnostic write")


def inspect_events(path: Path, report: dict, enc) -> list[dict]:
    runs = json.loads(gzip.decompress(path.read_bytes()))["runs"]
    by_key = {(r["profile"], r["round"], r["kind"], r["case"]): r for r in report["cases"]}

    def count(body: str) -> int:
        return len(enc.encode_ordinary(body))

    result = []
    for run in runs:
        for record in run["repos"].values():
            repo = json.loads(record["create"]["body"])["id"]
            root = "/v1/repos/" + repo
            for event in record["events"]:
                if event["kind"] != "lookup":
                    continue
                pid = run["ids"][event["targets"][0]]
                key = (run["profile"], run["round"], "lookup" if run["round"] else "deep",
                       event["label"])
                raw = by_key[key]
                answer = raw["answers"][0]
                reply, = event["visible"]
                route = f"{root}/proposals/{pid}/receipt"
                check(reply["path"] == route and reply["request"] is None, "changed GET")
                obs = reply["observations"]
                verify_controls(obs, route, root, pid)
                ref = reference.read("lookup", pid, obs["lists"])
                ref_score = audit.score(ref, answer["oracle"])
                filtered = compact([{"id": pid, **{k: v for k, v in ref.items() if v is not None}}])
                checks = integrity(reply, event["state"], pid, answer["oracle"])
                status = classify(answer["observed"], answer["score"], checks, reply["status"])
                existing = pid in dict(event["state"]["proposals"])
                result.append({
                    "profile": key[0], "round": key[1], "kind": key[2], "case": key[3],
                    "existing": existing, "http": reply["status"], "classification": status,
                    "matched_answer": existing and status == "correct" and ref_score["complete"],
                    "answer": answer, "checks": checks,
                    "list_facts": ref, "list_score": ref_score,
                    "receipt_tokens": count(reply["body"]),
                    "list_tokens": sum(count(x["body"]) for x in obs["lists"]),
                    "filtered_list_tokens": count(filtered),
                    "evidence": lookup_evidence(reply, event["state"], repo, pid, count),
                })
    check(len(result) == sum(r["kind"] in {"lookup", "deep"} for r in by_key.values()),
          "missing lookup or duplicate case")
    return result


def costs(rows: list[dict]) -> dict:
    return {"cases": len(rows), **{
        key: sum(r[key] for r in rows) for key in
        ("receipt_tokens", "list_tokens", "filtered_list_tokens")
    }}


def aggregate(rows: list[dict], stable: bool) -> dict:
    ordinary = [r for r in rows if r["kind"] == "lookup"]
    existing = [r for r in ordinary if r["existing"]]
    eligible = [r for r in existing if r["matched_answer"]]
    pair = costs(eligible)
    records = [r for r in existing if r["evidence"]["related_promotions"]]
    promoted = [r for r in existing if r["answer"]["oracle"]["included"]]
    complete_access = {"inline", "direct", "expanded", "history"}
    served = [r for r in records if r["evidence"]["access"] in complete_access]
    known = [r for r in existing if r["answer"]["oracle"]["included"] is False]
    return {
        "all_queries": costs(ordinary),
        "existing_queries": costs(existing),
        "missing_or_foreign_queries": costs([r for r in ordinary if not r["existing"]]),
        "existing_correct_on_both": pair,
        "matched_reduction_pct": (
            round(100 * (1 - pair["receipt_tokens"] / pair["list_tokens"]), 2)
            if stable and pair["list_tokens"] else None
        ),
        "matched_reduction_vs_local_filter_pct": (
            round(100 * (1 - pair["receipt_tokens"] / pair["filtered_list_tokens"]), 2)
            if stable and pair["filtered_list_tokens"] else None
        ),
        "by_outcome": {"promoted": costs(promoted), "not_promoted": costs(known)},
        "by_round": [
            {"profile": p, "round": n,
             **costs([r for r in eligible if (r["profile"], r["round"]) == (p, n)])}
            for p, n in sorted({(r["profile"], r["round"]) for r in ordinary})
        ],
        "answers": dict(Counter(r["classification"] for r in ordinary)),
        "potential_false_successes": sum(r["checks"]["potential_false_success"] for r in ordinary),
        "gate_queries": sum(r["case"] == "gate" for r in ordinary),
        "gate_explanations": sum(r["checks"]["gate_explanation"] for r in ordinary if r["case"] == "gate"),
        "gate_records": sum(r["evidence"]["failed_gate_record"] for r in ordinary if r["case"] == "gate"),
        "direct_evidence_http_existing": dict(Counter(str(r["evidence"]["direct_http"]) for r in existing)),
        "direct_evidence_complete_for_visible_records": sum(
            r["evidence"]["direct_complete_for_visible_records"] for r in existing),
        "expanded_disagreements": sum(r["evidence"]["same_expanded_facts"] is False for r in existing),
        "evidence_access_existing": dict(Counter(r["evidence"]["access"] for r in existing)),
        "matching_promotion_queries": len(records),
        "matching_promotion_evidence_served": len(served),
        "matching_promotion_evidence_in_legacy_list": sum(
            r["evidence"]["legacy_list_has_promotion_evidence"] for r in records),
        "promoted_evidence_served": sum(
            r["evidence"]["access"] in complete_access for r in promoted),
        "receipt_plus_evidence_when_served": {
            "cases": len(served),
            "receipt_tokens": sum(r["receipt_tokens"] for r in served),
            "additional_tokens": sum(r["evidence"]["extra_tokens"] for r in served),
            "list_tokens": sum(r["evidence"]["legacy_list_tokens"] for r in served),
        },
        "deep_history": next((r for r in rows if r["kind"] == "deep"), None),
    }


def analyze_arm(paths: dict[str, Path], base: dict, enc) -> dict:
    default = audit.audit(paths["reference"], enc)
    receipt = audit.audit(paths["candidate"], enc)
    check(default["client"] == "reference" and receipt["client"] == "candidate", "bad arm names")
    check(default["server_sha256"] == receipt["server_sha256"], "binary changed between runs")
    check(base["smoke"] == default["smoke"] == receipt["smoke"], "mixed smoke/full runs")
    stable = base["state_sha256"] == default["state_sha256"] == receipt["state_sha256"]
    rows = inspect_events(paths["candidate"], receipt, enc)
    return {
        "state_matches_baseline_and_default": stable,
        "server_sha256": receipt["server_sha256"],
        "default": {k: default[k] for k in ("archive_sha256", "state_sha256", "by_workflow")},
        "receipt": {k: receipt[k] for k in ("archive_sha256", "state_sha256", "by_workflow")},
        "attempt_cases": [r for r in receipt["cases"] if r["kind"] == "attempt"],
        "summary": aggregate(rows, stable), "lookup_cases": rows,
    }


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--baseline", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True, help="new report file")
    p.add_argument("batches", nargs="+", type=Path, help="one or more batch.py output directories")
    args = p.parse_args()
    check(not args.out.exists(), "Use a fresh output file")
    enc = audit.encoding()
    base = audit.audit(args.baseline, enc)
    check(base["client"] == "reference", "baseline requires reference client")
    arms = {}
    failed = False
    for folder in args.batches:
        files = {}
        for record in json.loads((folder / "index.json").read_text()):
            name, client = record["arm"], record["client"]
            check(client not in files.setdefault(name, {}), "duplicate arm entry")
            path = folder / record["file"]
            check(path.parent.resolve() == folder.resolve(), "outside batch directory")
            if record["status"] == "ok":
                check(digest(path.read_bytes()) == record["sha256"], "archive digest mismatch")
                files[name][client] = path
            else:
                files[name][client] = None
        for name, paths in files.items():
            check(name not in arms, "duplicate arm")
            if not all(paths.get(c) for c in ("reference", "candidate")):
                print(name, "incomplete capture")
                arms[name] = {"status": "incomplete_capture"}
                failed = True
                continue
            try:
                result = analyze_arm(paths, base, enc)
            except (ValueError, KeyError, TypeError, IndexError) as error:
                print(name, "audit failed", type(error).__name__, str(error))
                arms[name] = {"status": "audit_failed", "error": type(error).__name__}
                failed = True
                continue
            summary = result["summary"]
            print(name, summary["existing_correct_on_both"], summary["answers"],
                  "state match", result["state_matches_baseline_and_default"])
            arms[name] = result
            failed |= not result["state_matches_baseline_and_default"]
    check(bool(arms), "no requested arms")
    report = {"baseline": {k: base[k] for k in
                           ("archive_sha256", "server_sha256", "state_sha256", "by_workflow",
                            "tiktoken", "encoding", "smoke")}, "arms": arms}
    with args.out.open("x") as f:
        json.dump(report, f, sort_keys=True, indent=2)
        f.write("\n")
    raise SystemExit(int(failed))


if __name__ == "__main__":
    main()
