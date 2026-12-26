"""Read the recorded Aether/Verus promotion without starting any process or service.

Every file in a completed public trial is UTF-8. A compressed JSON object
stores path -> literal file contents. Extract only validated names and never
execute recorded data. Use the independent checkout's audit implementation.
"""
from __future__ import annotations

import argparse
import gzip
import json
from pathlib import Path
import tempfile
import sys

KIT = Path(__file__).resolve().parent
sys.path.insert(0, str(KIT / "promotion"))
from gate import put, read, require, sha, valid  # noqa: E402
from evidence import inspect  # noqa: E402


def summary(run: Path) -> dict:
    inspect(run)
    db = read(run / "postgres.json")
    plan = read(run / "plan.json")
    http = read(run / "http/traffic.json")
    feature = db["heads"][1]
    snap = feature["snapshot_id"]
    result = read(run / "audit" / snap / "verus.json")["verification-results"]
    return {
        "intent_sha256": plan["intent"],
        "binding_sha256": sha((run / "plan.json").read_bytes()),
        "repo": db["repo"]["id"], "head": db["repo"]["head"],
        "revision": db["repo"]["sequence"], "promotion": feature["promotion_id"],
        "snapshot": snap, "candidate_files": len(plan["candidate"]),
        "feature_sha256": db["snapshots"][1]["content_hash"],
        "verus": result, "gate_commands": len(plan["commands"]),
        "http": {record["label"]: record["status"] for record in http},
        "head_unchanged_after_rejection": True,
        "success_despite_missing_receipt": read(run / "http/invalid-receipt.response")["success"],
        "canonical_matches_after_restart": True,
    }


def restore(directory: Path, dest: Path):
    # No archive links, permission bits, absolute names or parent references.
    with gzip.open(directory / "run.json.gz", "rb") as f:
        content = f.read(48 * 1024 * 1024 + 1)
    require(len(content) <= 48 * 1024 * 1024, "oversized record")
    items = json.loads(content)
    require(all(valid(k) and isinstance(v, str) for k, v in items.items()), "bad file")
    dest.mkdir(parents=True, exist_ok=False)
    put(dest, {name: data.encode() for name, data in items.items()})
    result = summary(dest)
    require(result == read(directory / "summary.json"), "summary mismatch")
    return result


def pack(build: Path, dest: Path):
    """For a trusted, inspected public experiment only. Review contents before sharing."""
    run = build / "run"
    result = summary(run)
    require({p.name for p in run.iterdir()} == {
        "baseline", "candidate", "canonical", "context", "intent.txt", "plan.json",
        "audit", "http", "postgres.json",
    }, "unexpected work files")
    content = {}
    for p in sorted(run.rglob("*")):
        require(not p.is_symlink(), "linked data")
        if p.is_file():
            name = p.relative_to(run).as_posix()
            require(valid(name), "bad filename")
            content[name] = p.read_bytes().decode("utf-8")
    raw = json.dumps(content, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode()
    dest.mkdir(parents=True, exist_ok=False)
    (dest / "run.json.gz").write_bytes(gzip.compress(raw, mtime=0))
    (dest / "build.json").write_bytes((build / "build.json").read_bytes())
    (dest / "summary.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    with tempfile.TemporaryDirectory() as d:
        restore(dest, Path(d).resolve() / "roundtrip")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("record", type=Path)
    parser.add_argument("--out", type=Path, help="Expand the full audit in a new directory")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        dest = args.out or (Path(temp) / "run")
        print(json.dumps(restore(args.record, dest.resolve()), indent=2))
