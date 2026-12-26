"""Build the PostgreSQL product from the 34 files returned after restart."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]

import candidate  # noqa: E402
import native  # noqa: E402
import rebuild  # noqa: E402
import transcript  # noqa: E402
import transport  # noqa: E402


def build(root, out, target, offline=False, cli=False):
    env = dict(os.environ, CARGO_TARGET_DIR=str(target), CARGO_INCREMENTAL="0",
               CARGO_PROFILE_DEV_DEBUG="0", CARGO_PROFILE_TEST_DEBUG="0")
    command = ["cargo", "build", "--locked", "--manifest-path", "aether-rs/Cargo.toml",
               "--no-default-features", "--features", "db-postgres", "-p", "server"]
    if cli:
        command += ["-p", "cli"]
    if offline:
        command.append("--offline")
    sp.run(command, cwd=root, env=env, check=True)
    shutil.copy2(target / "debug/server", out / "server-pg")
    if cli:
        shutil.copy2(target / "debug/cli", out / "cli")


def materialize(trial, target, config, offline=False):
    native.require(not trial.is_relative_to(rebuild.REPO), "use a directory outside the clone")
    run = trial / "promotion/run"
    summary = transcript.summary(run)
    release = trial / "product"
    hashes = candidate.assemble(trial / "control-copy")
    src = candidate.materialize(run, release, hashes)
    gate = native.read(run / "audit" / summary["snapshot"] / "test-0.stdout")
    checked = release / "checked"
    report = transport.build(config, src / "aether_rattle/port", checked)
    native.require(report["exit"] == 0, "Rattle rebuild failed")
    for field in ("files", "command", "compiler", "bazel", "outputs", "axiom_file"):
        native.require(report[field] == gate["build"][field], "rebuild differed on " + field)
    transport.install(config, checked, release)
    base = trial / "baseline"
    rebuild.checkout("baseline", base / "src", candidate.baseline())
    build(base / "src", base, target, offline)
    build(src, release, target, offline, cli=True)
    outcome = {
        "canonical": hashes, "snapshot": summary["snapshot"],
        "checked_executable": report["outputs"]["receipt"],
        "baseline_sha256": native.digest(base / "server-pg"),
        "server_sha256": native.digest(release / "server-pg"),
        "cli_sha256": native.digest(release / "cli"),
    }
    native.write(trial / "product.json", outcome)
    print("Rebuilt both servers and the checked receipt program from the restart readback and Git",
          flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--trial", type=Path, required=True)
    cli.add_argument("--target", type=Path)
    cli.add_argument("--offline", action="store_true")
    args = cli.parse_args()
    trial = args.trial.resolve()
    materialize(trial, (args.target or trial / "product-target").resolve(),
                native.read(trial / "rattle-settings.json"), args.offline)
