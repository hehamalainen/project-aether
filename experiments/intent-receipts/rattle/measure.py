"""Run the original PostgreSQL workloads and record the receipt program's actual I/O."""
from __future__ import annotations

import argparse
from pathlib import Path
import subprocess as sp
import sys

HERE = Path(__file__).resolve().parent
KIT = HERE.parent
M = KIT / "measurement"
sys.path.insert(0, str(HERE))

import native  # noqa: E402
import tap  # noqa: E402


def invoke(*args, save=None):
    cmd = [sys.executable, "-B", *args]
    if save is None:
        sp.run(cmd, check=True)
    else:
        with save.open("xb") as f:
            sp.run(cmd, check=True, stdout=f)


def analyze(out, tokens=False):
    base = out / "baseline.json.gz"
    batch = out / "batch"
    invoke(M / "facts.py", base, batch, save=out / "facts.json")
    invoke(M / "retry_cold.py", out / "retry", "--out", out / "retry.json")
    if tokens:
        invoke(M / "compare.py", "--baseline", base, "--out", out / "analysis.json", batch)
        invoke(M / "brief.py", base, batch, save=out / "results.md")
    facts = native.read(out / "facts.json")["rattle"]
    stats = native.read(out / "retry.json")["rattle"]
    print(facts["candidate"], flush=True)
    print("retained", stats["retained_with_stderr"], "of", stats["expected_gate_records"],
          "denials, matched", stats["correct_of_20"], "retry answers", flush=True)
    native.require(facts["matched_promotion_state"] and stats["matched_state"], "changed promotions")


def measure(trial, tokens=False):
    out = trial / "observations"
    out.mkdir()
    folder = tap.install(trial)
    product = native.read(trial / "product.json")
    baseline, server = trial / "baseline/server-pg", folder / "server-pg"
    for file, key in [(baseline, "baseline"), (server, "server"), (folder / "cli", "cli")]:
        native.require(native.digest(file) == product[key + "_sha256"], "unexpected build")
    invoke(M / "collect.py", "--server", baseline, "--output", out / "baseline.json.gz")
    invoke(M / "batch.py", "--out", out / "batch", f"rattle={server}")
    invoke(M / "retry_cold.py", out / "retry", f"baseline={baseline}", f"rattle={server}")
    invoke(KIT / "cli_demo.py", "--build", folder, "--out", out / "cli.json")
    analyze(out, tokens)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--trial", type=Path, required=True)
    cli.add_argument("--tokens", action="store_true")
    args = cli.parse_args()
    measure(args.trial.resolve(), args.tokens)
