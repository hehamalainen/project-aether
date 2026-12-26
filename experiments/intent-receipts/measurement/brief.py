"""Render a compact comparison directly from published archives. No server needed."""

import gzip
import json
import subprocess
import sys
import tempfile
from pathlib import Path


def old_canonical_rows(path: Path) -> str:
    """Count historical queries whose evidence has an old head still marked canonical."""
    captures = json.loads(gzip.decompress(path.read_bytes()))
    count = 0
    available = False
    for run in captures["runs"]:
        for repo in run["repos"].values():
            for event in repo["events"]:
                if event["kind"] != "lookup":
                    continue
                direct = event["visible"][0]["observations"]["direct"]
                if direct["status"] != 200:
                    continue
                bundle = json.loads(direct["body"])
                heads = bundle.get("heads", []) + [bundle.get("head")]
                state = event["state"]
                pid = run["ids"][event["targets"][0]]
                available |= any(head is not None for head in heads)
                earlier = {v["head"] for v in state["versions"]
                           if pid in v["included"] and v["head"] != state["head"]}
                count += any(h and h["id"] in earlier and h["is_canonical"] for h in heads)
    return str(count) if available else "unavailable"


def main() -> None:
    if len(sys.argv) < 3:
        raise SystemExit("Usage: python3 -B brief.py BASELINE.json.gz BATCH_DIR [BATCH_DIR ...]")
    baseline, *batches = sys.argv[1:]
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "detail.json"
        code = subprocess.run(
            [sys.executable, "-B", str(Path(__file__).with_name("compare.py")),
             "--baseline", baseline, "--out", str(out), *batches],
            stdout=sys.stderr, check=False,
        ).returncode
        if not out.exists():
            raise SystemExit(code or 1)
        data = json.loads(out.read_text())
    archives = {
        row["arm"]: Path(directory) / row["file"]
        for directory in batches
        for row in json.loads((Path(directory) / "index.json").read_text())
        if row["client"] == "candidate" and row["status"] == "ok"
    }
    print("# PostgreSQL receipt replay\n")
    print("The token comparison covers existing proposals with correct answers on both paths. "
          "Each receipt is paired with list queries on the same repository state. "
          "Counts use o200k_base on response bodies. A correct answer identifies the "
          "revision or current proposal status. The list filter retains only recovered facts.\n")
    print("| Arm | Matched / existing | Lists | Receipt | Locally filtered lists | Reduction vs lists | State match |")
    print("|---|---:|---:|---:|---:|---:|---|")
    evidence = []
    for arm, result in data["arms"].items():
        if "summary" not in result:
            print(f"| {arm} | {result['status']} | — | — | — | — | — |")
            continue
        s = result["summary"]
        m = s["existing_correct_on_both"]
        pct = s["matched_reduction_pct"]
        change = f"{pct:.2f}%" if pct is not None else "—"
        stable = "yes" if result["state_matches_baseline_and_default"] else "no"
        print(f"| {arm} | {m['cases']}/{s['existing_queries']['cases']} | {m['list_tokens']:,} "
              f"| {m['receipt_tokens']:,} | {m['filtered_list_tokens']:,} | {change} | {stable} |")
        deep = s["deep_history"]
        old = "skipped"
        if deep:
            access = deep["evidence"]["access"].replace("_", " ")
            if access == "history miss":
                access = "evidence missing from list"
            old = f"{deep['classification']}, {access}"
        evidence.append(
            f"| {arm} | {s['matching_promotion_evidence_served']}/{s['matching_promotion_queries']} "
            f"| {s['gate_records']}/{s['gate_queries']} | {s['potential_false_successes']} "
            f"| {old} | {old_canonical_rows(archives[arm])} |"
        )
    print("\n| Arm | Related promotion evidence | Failed gate records | False success flags "
          "| Revision 1 after 101 commits | Old head flags |")
    print("|---|---:|---:|---:|---|---:|")
    print("\n".join(evidence))
    print("\nEvidence counts include related exclusions. A correct status alone cannot explain "
          "which gate failed. The final column counts lookups whose dedicated evidence route "
          "returns a historical head still marked canonical. The repository head determines "
          "which revision is current. The history probe is excluded from the token comparison.")
    raise SystemExit(code)


if __name__ == "__main__":
    main()
