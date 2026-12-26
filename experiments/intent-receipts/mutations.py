"""Run the product's unmodified Rust tests against the same variants used by Verus.

This is a post hoc sensitivity check. The edits were designed to challenge
the proofs. This does not score a human reviewer or the conventional build.
"""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess as sp
import sys
import tempfile

from rebuild import KIT, checkout, digest, initial_files

RESOLVED = KIT / "decisions/resolved"
sys.path.insert(0, str(RESOLVED))
from challenge import CONTROLS, CORE  # noqa: E402

TEST = ["cargo", "test", "--manifest-path", "aether-rs/Cargo.toml",
        "--offline", "--locked", "--workspace", "--no-fail-fast", "--", "--test-threads=1"]


def run_trial(root, target, logs, original, index, proof, expected):
    label, old, new = CONTROLS[index]
    if (proof["change"], proof["before"], proof["after"]) != (label, old, new):
        raise ValueError(f"{label} mismatch with recorded proof input")
    if old and original.count(old) != 1:
        raise ValueError("ambiguous change")
    src = original.replace(old, new) if old else original
    (root / CORE).write_bytes(src.encode())
    env = dict(os.environ, CARGO_TARGET_DIR=str(target), CARGO_INCREMENTAL="0",
               CARGO_PROFILE_DEV_DEBUG="0", CARGO_PROFILE_TEST_DEBUG="0",
               CARGO_NET_OFFLINE="true")
    env.pop("DATABASE_URL", None)
    proc = sp.run(TEST, cwd=root, env=env, capture_output=True, timeout=1200)
    for stream in ("stdout", "stderr"):
        (logs / f"{index}.{stream}").write_bytes(getattr(proc, stream))
    rows = re.findall(r"^test (.+?) \.\.\. (ok|FAILED|ignored.*)$", proc.stdout.decode(), re.M)
    executed = sorted(name for name, result in rows if result in ("ok", "FAILED"))
    bad = sorted(name for name, result in rows if result == "FAILED")
    if not executed or (expected is not None and executed != expected) or (
            proc.returncode != 0 and not bad) or (index == 0 and (proc.returncode or bad)):
        raise RuntimeError(f"Compilation or test harness error. Inspect {logs}/{index}.*")
    if (root / CORE).read_text() != src:
        raise ValueError("source changed during run")
    return {
        "change": label, "core_sha256": digest(src.encode()), "exit": proc.returncode,
        "passed": len(executed) - len(bad), "failed": bad,
        "verus_exit": proof["exit"], "verus_errors": proof["errors"],
    }, executed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="Fresh local output directory")
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    target = Path(os.environ.get("CARGO_TARGET_DIR", out / "target")).resolve()
    proofs = json.loads((RESOLVED / "challenge.json").read_bytes())
    if len(proofs) != len(CONTROLS):
        raise ValueError("control list differs")
    with tempfile.TemporaryDirectory(dir=out) as d:
        src = Path(d) / "product"
        checkout("resolved", src, initial_files())
        original = (src / CORE).read_text()
        names = None
        rows = []
        for i, proof in enumerate(proofs):
            row, names = run_trial(src, target, out, original, i, proof, names)
            rows.append(row)
            print(row["change"], row["passed"], "passed,", len(row["failed"]), "failed", flush=True)
    (out / "results.json").write_text(json.dumps({
        "argv": TEST, "tests": names, "variants": rows,
    }, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
