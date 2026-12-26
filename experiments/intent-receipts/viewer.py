"""Build the portable, offline evidence reader from the saved Git data."""

from __future__ import annotations

import argparse
import gzip
import json
from pathlib import Path
import sys

KIT = Path(__file__).resolve().parent
R = KIT / "records"
D = R / "measurements"
sys.path.insert(0, str(KIT / "measurement"))
from facts import failed_gate_records  # noqa: E402
from protocol import check, digest  # noqa: E402


def get(p):
    data = p.read_bytes()
    return json.loads(gzip.decompress(data) if p.suffix == ".gz" else data)


def render_inputs():
    repaired = (D / "analysis.json.gz").is_file()
    report = get(D / ("analysis.json.gz" if repaired else "first-analysis.json.gz"))
    cases = {}
    for folder in ["revised-public", *(["repaired-public"] if repaired else [])]:
        for entry in get(D / folder / "index.json"):
            if entry["client"] != "candidate":
                continue
            name = entry["arm"]
            detail = report["arms"][name]
            summary = detail["summary"]
            path = D / folder / entry["file"]
            check(digest(path.read_bytes()) == entry["sha256"] == detail["receipt"]["archive_sha256"],
                  "unrecognized source archive")
            rows = {(r["profile"], r["round"], r["case"]): r for r in detail["lookup_cases"]}
            examples = {}
            for run in get(path)["runs"]:
                for repo in run["repos"].values():
                    for e in repo["events"]:
                        if e["kind"] != "lookup":
                            continue
                        label = e["label"]
                        row = rows[run["profile"], run["round"], label]
                        visible = e["visible"][0]
                        proposal = run["ids"][e["targets"][0]]
                        state = e["state"]
                        seq = next((v["sequence"] for v in state["versions"] if proposal in v["included"]), None)
                        status = dict(state["proposals"]).get(proposal)
                        direct = visible["observations"]["direct"]
                        full = json.loads(direct["body"]) if direct["status"] == 200 else {}
                        failed = [dict((field, g[field]) for field in ("gate_name", "exit_code", "status"))
                                  for g in failed_gate_records(full)]
                        key = f'{run["profile"]}/{run["round"]}/{label}'
                        examples[key] = {
                            "sequence": seq, "head": state["sequence"], "status": status, "gate": failed,
                            "response": visible["body"], "http": visible["status"], "cost": row["receipt_tokens"],
                            "subject": proposal, "full_status": direct["status"], "lists": row["list_tokens"],
                            "evidence": row["evidence"]["direct_tokens"],
                            "local": row["filtered_list_tokens"], "baseline_ok": row["list_score"]["complete"],
                            "answer_ok": row["classification"], "request": visible["path"],
                        }
            check(len(examples) == 79, "incomplete record")
            cases[name] = {
                "data": examples, "match": detail["state_matches_baseline_and_default"],
                "cost": summary["existing_correct_on_both"], "gates": summary["gate_records"],
                "explain": summary["gate_explanations"], "pct": summary["matched_reduction_pct"],
                "proof": get(R / "promotions" / name / "summary.json")
                if name in ("resolved", "formal-repair") else None,
            }
    return {
        "intent": (KIT / "protocol/intent.txt").read_text().strip(),
        "cases": cases, "edits": get(R / "mutations.json")["variants"][1:],
        "base": get(R / "builds/resolved.json")["base"],
    }


def render():
    payload = json.dumps(render_inputs(), ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    layout = (KIT / "viewer-template.html").read_text()
    check(layout.count("__RECEIPT_DATA__") == 1, "invalid template")
    return layout.replace("__RECEIPT_DATA__", payload.replace("<", r"\u003c")).encode()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True, help="New .html file")
    args = cli.parse_args()
    html = render()
    with args.out.open("xb") as f:
        f.write(html)
    print("Saved", args.out, len(html), "bytes")
