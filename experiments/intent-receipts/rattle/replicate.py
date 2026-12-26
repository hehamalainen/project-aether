"""Live matched-port replication, including proof refusals and PostgreSQL restart."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys

HERE = Path(__file__).resolve().parent
KIT = HERE.parent
sys.path.insert(0, str(HERE))

import candidate  # noqa: E402
import challenge  # noqa: E402
import counterexample  # noqa: E402
import frames  # noqa: E402
import measure  # noqa: E402
import native  # noqa: E402
import product  # noqa: E402
import refusal  # noqa: E402
import transport  # noqa: E402

REPO = candidate.rebuild.REPO
RATTLE = "3237c1496bb7566637d2bacf51c67d8c984d4e56"


def settings(opt):
    if opt.queue:
        queue = opt.queue.resolve(strict=True)
        native.require((queue / "ready").is_file(), "start the private Linux worker")
        return {"queue": str(queue), "compiler": opt.compiler_sha256}
    if sys.platform != "linux" or not opt.bazel or not opt.cache:
        raise ValueError("use Linux with --cache and --bazel or an already running Linux worker")
    tree = opt.upstream.resolve(strict=True)
    native.require((tree / "build/rattle").is_file(), "expected the pinned upstream rattle/ subdirectory")
    revision = sp.check_output(["git", "-C", tree, "rev-parse", "HEAD"], text=True).strip()
    native.require(revision == RATTLE, "wrong upstream revision")
    sp.run(["git", "-C", tree.parent, "diff", "--quiet", "HEAD", "--"], check=True)
    return {"upstream": str(tree), "cache": str(opt.cache.resolve()),
            "bazel": str(opt.bazel.resolve(strict=True)), "compiler": opt.compiler_sha256}


def compare(trial):
    obs = trial / "observations"
    data = native.read(obs / "facts.json")
    expected = native.read(HERE / "records/observations/facts.json")
    native.require(data == expected, "different normalised PostgreSQL results")
    retry = native.read(obs / "retry.json")["rattle"]
    prior = native.read(HERE / "records/observations/retry.json")["rattle"]
    native.require({**retry, "server_sha256": prior["server_sha256"]} == prior, "different retry outcomes")
    recorded = native.read(HERE / "records/observations/frames.json")
    current = native.read(obs / "frames.json")
    native.require(current["counts"] == recorded["counts"], "different number of receipt calls")
    print("Matched the reported behavior including retry attribution and currentness.", flush=True)


def replicate(opt):
    out = opt.out.resolve()
    native.require(not out.exists() and not out.is_relative_to(REPO) and os.geteuid() != 0,
                   "use an ordinary user and a new private directory outside the clone")
    for exe in ("git", "initdb", "pg_ctl", "psql", "rustup", "rustc", "cargo", "python3"):
        native.require(shutil.which(exe), f"missing {exe}")
    config = settings(opt)
    verus = opt.verus.resolve(strict=True)
    if opt.verus_rustup_home:
        os.environ["AETHER_VERUS_RUSTUP_HOME"] = str(opt.verus_rustup_home.resolve(strict=True))
    out.mkdir(parents=True)
    native.write(out / "rattle-settings.json", config)
    src, trial = out / "input", out / "promotion"
    candidate.assemble(src)
    if not opt.offline:
        sp.run(["cargo", "fetch", "--locked", "--manifest-path", src / "source/aether-rs/Cargo.toml"],
               check=True)
    os.environ["CARGO_NET_OFFLINE"] = "true"
    os.environ["CARGO_TARGET_DIR"] = str(out / "control-target")
    # Warm the toolchain before entering the fixed 300 second command timeout.
    # This never replaces the gate's check of the actual submitted files.
    print("Checking the pinned Rattle program and warming dependencies", flush=True)
    report = transport.build(config, HERE / "port", out / "warm")
    native.require(report["exit"] == 0, f"warm-up failed, see {out / 'warm/build.log'}")
    measure.invoke(KIT / "promotion/reproduce.py", "--repo", REPO, "--out", trial,
                   "--verus", verus, "--author", src / "source", "--spec", src / "handoff.json",
                   "--intent", KIT / "protocol/intent.txt", "--offline")
    refusal.submit(trial, verus, out / "refusal")
    refusal.submit(trial, verus, out / "drift", both=True)
    counterexample.explain(native.read(out / "drift/difference.json"), out / "drift/bin/receipt-engine")
    product.materialize(out, out / "product-target", config, offline=True)
    measure.measure(out, opt.tokens)
    frames.process(out)
    measure.invoke(HERE / "boundary.py", "--trial", out)
    compare(out)
    challenge.run(config, out / "challenge")
    if opt.full:
        measure.invoke(HERE / "regression.py", "--trial", out, "--out", out / "regression")
        measure.invoke(HERE / "authors/rebuild.py", "--out", out / "drafts", "--host", "--full")
        measure.invoke(HERE / "authors/observe.py", "--trial", out, "--out", out / "hosts",
                       "--target", out / "product-target")
        if "queue" not in config:
            measure.invoke(HERE / "authors/libraries.py", "--config", out / "rattle-settings.json",
                           "--out", out / "library-builds")
        else:
            print("VM mode requires a separate Linux run for the six author library builds.")
    print("Completed the matched Rattle replication in", out, flush=True)


if __name__ == "__main__":
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    source = cli.add_mutually_exclusive_group(required=True)
    source.add_argument("--upstream", type=Path, help="Dedicated pinned checkout's rattle/ directory")
    source.add_argument("--queue", type=Path, help="Already running, trusted Linux VM worker")
    cli.add_argument("--cache", type=Path, help="Exclusive local Bazel output_user_root")
    cli.add_argument("--bazel", type=Path, default=shutil.which("bazel"), help="Bazel 9.3.1, not Bazelisk")
    cli.add_argument("--compiler-sha256", default=native.COMPILER)
    cli.add_argument("--verus", type=Path, required=True)
    cli.add_argument("--verus-rustup-home", type=Path)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--offline", action="store_true", help="Use cached Cargo dependencies")
    cli.add_argument("--tokens", action="store_true", help="Count o200k_base response tokens")
    cli.add_argument("--full", action="store_true", help="Also run the full suites and the original author hosts")
    replicate(cli.parse_args())
