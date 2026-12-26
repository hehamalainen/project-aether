"""Compare a fresh run against Git without requiring identical IDs or token counts."""

from __future__ import annotations

import argparse
import gzip
import json
from pathlib import Path
import sys

from rebuild import ARMS, KIT, digest
from transcript import summary

sys.path.insert(0, str(KIT / "measurement"))
from facts import run as recorded_facts  # noqa: E402
from retry_cold import report as retry_report  # noqa: E402

RECORDS = KIT / "records"
MEASURED = RECORDS / "measurements"
PAIRS = ({"reviewed", "resolved"}, {"review-repair", "formal-repair"})
FORMAL = {"resolved", "formal-repair"}


def read(path):
    raw = path.read_bytes()
    return json.loads(gzip.decompress(raw) if path.suffix == ".gz" else raw)


def compare(root: Path, expected_arms=None):
    differences = []

    def same(label, obtained, expected):
        if obtained != expected:
            differences.append(label)

    def verify_binary(key, file):
        same(f"trace binary {key} {file.name}", read(file)["metadata"]["server_sha256"],
             binaries[key])

    facts = recorded_facts(root / "baseline.json.gz", [root / "batch"])
    retry = retry_report(root / "retry")
    stored = read(MEASURED / "facts.json")
    retried = read(MEASURED / "retry.json")
    same("saved primary summary", read(root / "facts.json"), facts)
    same("saved retry summary", read(root / "retry.json"), retry)
    arms = set(facts) - {"baseline"}
    if expected_arms is not None:
        same("requested arms", arms, set(expected_arms))
    if (not arms <= set(stored) or not FORMAL & arms
            or any(pair & arms and not pair <= arms for pair in (*PAIRS, set(ARMS)))):
        raise ValueError(f"Unpaired or unknown versions {sorted(arms)}")
    same("retry coverage", set(retry), set(facts) - set(ARMS))
    binaries = {name: digest((root / "builds" / name / "server-pg").read_bytes()) for name in facts}
    verify_binary("baseline", root / "baseline.json.gz")
    for record in read(root / "batch/index.json"):
        verify_binary(record["arm"], root / "batch" / record["file"])
    for name in sorted(facts):
        same("decisions, snapshots or answers " + name, facts[name], stored[name])
        if name in retry:
            same("retry binary " + name, retry[name]["server_sha256"], binaries[name])
            same("retry results " + name, {k: v for k, v in retry[name].items() if k != "server_sha256"},
                 {k: v for k, v in retried[name].items() if k != "server_sha256"})
        if name == "baseline":
            continue
        if name in FORMAL:
            live = summary(root / "promotions" / name / "run")
            earlier = read(RECORDS / "promotions" / name / "summary.json")
            for field in ("candidate_files", "feature_sha256", "intent_sha256", "revision", "http",
                          "gate_commands", "head_unchanged_after_rejection", "canonical_matches_after_restart"):
                same(f"promotion {name} {field}", live[field], earlier[field])
            same(f"proof {name}", live["verus"], earlier["verus"])
        else:
            checks = read(root / "builds" / name / "checks.json")
            earlier = read(RECORDS / "replication/builds.json")[name]
            for field in ("tests", "proof", "pg", "sqlite"):
                same(f"build {name} {field}", checks.get(field), earlier.get(field))
    if (root / "analysis.json").exists():
        old = read(MEASURED / "analysis.json.gz")["arms"]
        new = read(root / "analysis.json")["arms"]
        same("token coverage", set(new), arms)
        for name, result in sorted(new.items()):
            observed = result["summary"]
            reference = old[name]["summary"]
            for field in ("answers", "gate_explanations", "gate_records", "matching_promotion_evidence_served",
                          "potential_false_successes", "expanded_disagreements"):
                same(f"lookup scoring {name} {field}", observed[field], reference[field])
            print(name, "response reduction", f'{observed["matched_reduction_pct"]:.2f}%',
                  "recorded", f'{reference["matched_reduction_pct"]:.2f}%')
    if differences:
        raise ValueError("Replication differed on " + ", ".join(differences))
    print("Matched the recorded outcomes for", len(arms), "versions and their baseline.")
    print("This comparison includes original failures. IDs and fresh token totals can differ.")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("run", type=Path)
    opt = p.parse_args()
    compare(opt.run.resolve(strict=True))
