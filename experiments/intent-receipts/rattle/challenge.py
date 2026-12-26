"""Run the 14 deliberate substitutions against the unchanged Rattle contracts."""
import argparse
import json
from pathlib import Path
import re

import mutate
import native
import transport

FUNCTIONS = (
    "same_id", "landing", "outcome", "landing", "is_current", "applies",
    "gate_failure", "fallback", "failed_status", "relevant", "relevant",
    "receipt", "head_flags", "head_flags",
)


def classify(log, code, function):
    failures = re.findall(r"^error: \x60(\w+)\x60 has goals that its tactic doesn't prove$", log, re.M)
    goals = re.findall(r"^    goal ([^:\n]+)", log, re.M)
    if code == 0:
        outcome = "built"
    elif (code == 1 and failures == [function] and goals
          and len(re.findall(r"^error(?:\[\w+\])?:", log, re.M)) == 1):
        outcome = "proof rejected"
    else:
        outcome = "other failure"
    return {"result": outcome, "failed_functions": failures, "goals": [g.strip() for g in goals]}


def run(config, out):
    out.mkdir(parents=True, exist_ok=False)
    mutate.generate(out / "faults")
    trials = []
    for i, (function, (name, _, _)) in enumerate(zip(FUNCTIONS, mutate.FAULTS, strict=True), 1):
        key = f"fault{i:02}"
        src = out / "faults" / key
        dest = out / "checks" / key
        report = transport.build(config, src, dest)
        log = dest / "build.log"
        native.require(report["files"] == native.sources(src), "wrong input")
        native.require(report["log_sha256"] == native.digest(log), "changed diagnostics")
        trial = {"change": name, "index": i, "expected_function": function,
                 **classify(log.read_text(), report["exit"], function)}
        trials.append(trial)
        native.write(out / "results.json", trials)
        print(json.dumps(trial), flush=True)
    native.require(all(t["result"] == "proof rejected" for t in trials), "inspect the failures")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--config", type=Path, required=True)
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    run(native.read(args.config), args.out.resolve())
