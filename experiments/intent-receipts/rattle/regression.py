"""Repeat the original SQLite and PostgreSQL test suites on the retrieved product."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import subprocess as sp
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]

import candidate  # noqa: E402
import native  # noqa: E402
import suites  # noqa: E402
import transport  # noqa: E402

EXTRA = "receipt_rattle::tests::rejects_invalid_receipt_frames"


def names():
    previous = native.read(HERE.parent / "records/replication/suites.json")["formal-repair"]
    return {k: {"passed": sorted([*previous[k]["passed"], EXTRA])} for k in ("sqlite", "postgres")}


def test(trial, out):
    if out.exists() or out.resolve().is_relative_to(candidate.rebuild.REPO) or os.geteuid() == 0:
        raise ValueError("use a new directory outside the clone and an unprivileged user")
    out.mkdir(parents=True)
    canonical = trial / "promotion/run/canonical"
    data = {str(f.relative_to(canonical)): f.read_bytes() for f in canonical.rglob("*") if f.is_file()}
    native.require(candidate.rebuild.manifest(data) == native.read(trial / "product.json")["canonical"],
                   "changed readback")
    config = native.read(trial / "rattle-settings.json")
    checked = trial / "product/checked"
    native.result(canonical / "aether_rattle/port", checked, config["compiler"])
    transport.install(config, checked, out / "target/debug")
    expected = names()
    # In the shared harness 'baseline' means use the supplied files without
    # applying another patch. The files include the complete promoted package.
    suites.run("baseline", out, {**candidate.baseline(), **data}, {"baseline": expected}, False)
    command = ["cargo", "clippy", "--offline", "--locked", "--no-deps", "--all-targets",
               "-p", "server", "-p", "services", "-p", "models", "-p", "cli"]
    with (out / "clippy.log").open("xb") as log:
        sp.run(command, cwd=out / "baseline/aether-rs", check=True, stdout=log, stderr=sp.STDOUT,
               env=dict(os.environ, CARGO_TARGET_DIR=str(out / "target"),
                        CARGO_PROFILE_DEV_DEBUG="0", CARGO_PROFILE_TEST_DEBUG="0", CARGO_INCREMENTAL="0"))
    for label, record in expected.items():
        record.update(exit=0, log_sha256=native.digest(out / f"baseline-{label}.log"))
    expected["clippy"] = {"exit": 0, "argv": command, "log_sha256": native.digest(out / "clippy.log")}
    native.write(out / "summary.json", expected)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--trial", required=True, type=Path)
    cli.add_argument("--out", required=True, type=Path)
    args = cli.parse_args()
    test(args.trial.resolve(), args.out.resolve())
