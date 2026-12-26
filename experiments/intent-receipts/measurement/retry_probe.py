"""Out-of-sample follow-up after the initial gate evidence failure. No token claim."""

from __future__ import annotations

import argparse
import gzip
import json
from pathlib import Path
import re

from facts import normalized
from local import configure, laboratory, observe
from protocol import PROFILES, check, compact, digest, submission

LABELS = ("alpha", "beta")
STEPS = ("deny-alpha", "deny-beta", "open-beta", "open-alpha", "advance")


def name(tag):
    return "only-" + tag


def install(sql, repo, profile, tag):
    configure(sql, repo, profile, False)
    if tag:
        config = compact([{
            "name": name(tag), "required": True,
            "command": f'echo failed >> "$HOME/gate.log"; echo proof-record-{tag} >&2; exit 1',
        }])
        check("'" not in config and tag in LABELS, "unexpected gate")
        sql(f"UPDATE aether_repositories SET gate_config='{config}' WHERE id='{repo}'")


def collect(server: Path):
    results = []
    with laboratory(server) as (home, sql, send):
        for profile in PROFILES:
            prefix = "probe-" + profile
            created = send("/v1/repos", {"name": prefix})
            repo = json.loads(created["body"])["id"]
            root = "/v1/repos/" + repo
            install(sql, repo, profile, None)
            inputs = {}
            ids = {}
            for tag in (*LABELS, "advance"):
                inputs[tag] = send(root + "/proposals", submission(tag, prefix))
                check(inputs[tag]["status"] == 201, "unexpected submission status")
                ids[tag] = json.loads(inputs[tag]["body"])["proposal_id"]
            phases = []
            for step in STEPS:
                tag = step.split("-")[-1]
                install(sql, repo, profile, tag if step.startswith("deny") else None)
                attempt = send(root + "/promotions", {"proposal_ids": [ids[tag]]})
                before = observe(home, sql, repo)
                reads = {}
                for key in LABELS:
                    route = root + "/proposals/" + ids[key] + "/receipt"
                    reads[key] = {"short": send(route), "full": send(route + "/evidence")}
                after = observe(home, sql, repo)
                phases.append({"step": step, "reply": attempt, "before": before,
                               "after": digest(compact(after).encode()), "reads": reads})
            results.append({"created": created, "profile": profile, "ids": ids,
                            "inputs": inputs, "steps": phases})
    data = compact({"server_sha256": digest(server.read_bytes()),
                    "collector": digest(Path(__file__).read_bytes()), "runs": results})
    # Synthetic storage prefixes in full evidence are machine-specific.
    # This exploratory probe does not contribute to any of the token counts.
    data = re.sub(r"/(?:[\w.-]+/)*ae-lab-[a-z0-9_]{8}/\.aether/", "fixture://probe/", data)
    return gzip.compress(data.encode(), mtime=0)


def gate_rows(item):
    if isinstance(item, dict):
        if "gate_name" in item and "status" in item:
            yield item
        for v in item.values():
            yield from gate_rows(v)
    elif isinstance(item, list):
        for v in item:
            yield from gate_rows(v)


def analyze(data):
    check(data["collector"] == digest(Path(__file__).read_bytes()), "probe source changed")
    check([run["profile"] for run in data["runs"]] == list(PROFILES), "missing profile")
    states, reports = [], []
    seen_failures = 0
    for run in data["runs"]:
        profile = run["profile"]
        repo = json.loads(run["created"]["body"])["id"]
        root = "/v1/repos/" + repo
        labels = {v: k for k, v in run["ids"].items()}
        check(set(labels.values()) == {*LABELS, "advance"}, "incomplete subjects")
        for key, pid in run["ids"].items():
            record = run["inputs"][key]
            check(record["request"] == submission(key, "probe-" + profile)
                  and json.loads(record["body"])["proposal_id"] == pid, "wrong input")
        check([s["step"] for s in run["steps"]] == list(STEPS), "wrong order")
        for i, phase in enumerate(run["steps"]):
            s = phase["step"]
            state = phase["before"]
            check(phase["after"] == digest(compact(state).encode()), "state changed after reads")
            if s.startswith("deny"):
                check(state["gate_failures"] > seen_failures, "denial did not execute")
            seen_failures = state["gate_failures"]
            expected_id = run["ids"][s.split("-")[-1]]
            check(phase["reply"]["request"] == {"proposal_ids": [expected_id]}, "wrong attempt")
            states.append([profile, s, phase["reply"]["status"], normalized(state, labels)])
            for j, key in enumerate(LABELS):
                pid = run["ids"][key]
                reads = phase["reads"][key]
                route = root + "/proposals/" + pid + "/receipt"
                check(reads["short"]["path"] == route and reads["full"]["path"] == route + "/evidence",
                      "wrong subject")
                detail = reads["full"]
                full = json.loads(detail["body"]) if detail["status"] == 200 else {}
                short = reads["short"]
                body = json.loads(short["body"]) if short["status"] == 200 else {}
                first = next((v["sequence"] for v in state["versions"] if pid in v["included"]), None)
                revision = body.get("revision") or {}
                included = body.get("made_it_in", body.get("promoted"))
                raw = [g for g in gate_rows(full) if g.get("status") == "FAIL"]
                present = any(g["gate_name"] == name(key) and g.get("exit_code") == 1
                              and f"proof-record-{key}" in str(g.get("stderr")) for g in raw)
                other = LABELS[1-j]
                reason = compact(body.get("reason")).lower()
                reports.append({
                    "profile": profile, "step": s, "subject": key,
                    "proposal_status": dict(state["proposals"])[pid],
                    "actual_revision": first, "http": short["status"],
                    "answer_matches": (body.get("repo_id") == repo and body.get("proposal_id") == pid
                                       and included is (first is not None)
                                       and revision.get("head_sequence", revision.get("sequence")) == first),
                    "gate_expected": i >= j, "gate_record_with_stderr": present,
                    "mentions_failed_gate": "gate" in reason and "fail" in reason,
                    "foreign_gate_visible": (f"proof-record-{other}" in detail["body"]
                                              or name(other) in detail["body"]),
                })
    expected = [r for r in reports if r["gate_expected"]]
    return {"server_sha256": data["server_sha256"], "states_sha256": digest(compact(states).encode()),
            "correct_of_20": sum(r["answer_matches"] for r in reports),
            "expected_gate_records": len(expected),
            "retained_with_stderr": sum(r["gate_record_with_stderr"] for r in expected),
            "foreign_gate_visible": sum(r["foreign_gate_visible"] for r in reports),
            "early_gate_evidence": sum(r["gate_record_with_stderr"] and not r["gate_expected"] for r in reports),
            "cases": reports}


def report(folder):
    result = {f.name.split(".")[0]: analyze(json.loads(gzip.decompress(f.read_bytes())))
              for f in sorted(folder.glob("*.json.gz"))}
    check("baseline" in result and len(result) >= 2, "need baseline and candidates")
    for record in result.values():
        record["matched_state"] = record["states_sha256"] == result["baseline"]["states_sha256"]
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("binaries", nargs="*", help="NAME=SERVER. Omit to replay stored captures")
    args = parser.parse_args()
    if args.binaries:
        args.folder.mkdir(exist_ok=False, parents=True)
    for entry in args.binaries:
        label, path = entry.split("=", 1)
        check(re.fullmatch(r"[a-z0-9-]+", label), "invalid variant label")
        with (args.folder / f"{label}.json.gz").open("xb") as f:
            f.write(collect(Path(path).resolve(strict=True)))
    print(json.dumps(report(args.folder), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
