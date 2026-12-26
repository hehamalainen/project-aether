"""Post hoc compatibility test of the four original Cargo hosts with the original client."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile

import rebuild as drafts

M = drafts.KIT / "measurement"


def run(out, trial, target):
    out.mkdir(parents=True, exist_ok=False)
    base = drafts.inputs()
    servers = []
    for arm in sorted(drafts.CRATES):
        dest = out / arm
        source = dest / "src"
        drafts.restore(arm, source, base)
        env = dict(os.environ, CARGO_TARGET_DIR=str(target), CARGO_INCREMENTAL="0",
                   CARGO_NET_OFFLINE="true", CARGO_PROFILE_DEV_DEBUG="0")
        sp.run(["cargo", "build", "--locked", "--offline", "--manifest-path", "aether-rs/Cargo.toml",
                "-p", "server", "--no-default-features", "--features", "db-postgres"],
               cwd=source, env=env, check=True)
        executable = dest / "server-pg"
        shutil.copy2(target / "debug/server", executable)
        servers.append(f"{arm}={executable}")
    records = out / "observations"
    records.mkdir()
    with tempfile.TemporaryDirectory() as d:
        # Keep the new captures separate from the primary comparison.
        shutil.copyfile(trial / "observations/baseline.json.gz", Path(d) / "baseline.json.gz")
        py = [sys.executable, "-B"]
        sp.run([*py, M / "batch.py", "--out", records / "batch", *servers], check=True)
        with (records / "facts.json").open("xb") as f:
            sp.run([*py, M / "facts.py", Path(d) / "baseline.json.gz", records / "batch"],
                   stdout=f, check=True)
        sp.run([*py, M / "retry_cold.py", records / "retry", f"baseline={trial / 'baseline/server-pg'}",
                *servers, "--out", records / "retry.json"], check=True)
    stats = drafts.read(records / "facts.json")
    retry = drafts.read(records / "retry.json")
    for label in sorted(drafts.CRATES):
        data = stats[label]["candidate"]
        print(label, data["correct_existing_of_66"], "compatible responses;",
              data["explicit_failed_gate_record"], "gate records;",
              retry[label]["retained_with_stderr"], "records on retries")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--trial", type=Path, required=True)
    cli.add_argument("--target", type=Path)
    opt = cli.parse_args()
    if opt.out.resolve().is_relative_to(drafts.g.REPO):
        cli.error("Use a new private workspace outside the clone")
    run(opt.out.resolve(), opt.trial.resolve(), (opt.target or opt.out / "target").resolve())
