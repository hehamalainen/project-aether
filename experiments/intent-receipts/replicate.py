"""Repeat a local end-to-end Aether experiment from saved patches. No model calls."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys

from rebuild import ARMS, KIT, REPO
from compare_run import compare

PY = [sys.executable, "-B"]
M = KIT / "measurement"


def run(*args, env, save=None):
    cmd = [*PY, *args]
    print("+", *cmd, flush=True)
    if save is None:
        sp.run(cmd, check=True, env=env)
    else:
        with save.open("xb") as f:
            sp.run(cmd, check=True, env=env, stdout=f)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="A fresh local output directory")
    parser.add_argument("--verus", type=Path, required=True)
    parser.add_argument("--verus-rustup-home", type=Path, default=os.getenv("AETHER_VERUS_RUSTUP_HOME"))
    parser.add_argument("--offline", action="store_true", help="Use cached Cargo dependencies")
    parser.add_argument("--include-drafts", action="store_true", help="Also compile all four original submissions")
    parser.add_argument("--round", choices=("both", "first", "repair"), default="both")
    parser.add_argument("--tokens", action="store_true", help="Use the cached o200k_base tokenizer")
    args = parser.parse_args()
    out = args.out.resolve()
    if out.exists() or out.is_relative_to(REPO) or "CloudDocs" in str(out) or (Path.home() / "Library") in out.parents:
        parser.error("Choose a fresh local path outside the Git checkout")
    if os.geteuid() == 0:
        parser.error("PostgreSQL requires an unprivileged user")
    for exe in ("git", "initdb", "pg_ctl", "psql", "rustup", "rustc", "cargo"):
        if not shutil.which(exe):
            parser.error("missing executable " + exe)
    os.umask(0o077)
    verus = args.verus.resolve(strict=True)
    env = {k: v for k, v in os.environ.items()
           if k not in ("DATABASE_URL", "CARGO_TARGET_DIR", "AETHER_API_TOKEN", "AETHER_SERVER_URL")}
    env.update(CARGO_INCREMENTAL="0", CARGO_PROFILE_DEV_DEBUG="0", CARGO_PROFILE_TEST_DEBUG="0")
    if args.verus_rustup_home:
        env["AETHER_VERUS_RUSTUP_HOME"] = str(args.verus_rustup_home.resolve(strict=True))
    flags = ["--offline"] if args.offline else []
    if args.tokens:
        sp.run([sys.executable, "-B", "-c", "import audit; audit.encoding()"], cwd=M, check=True, env=env)
    run(KIT / "verify.py", env=env)
    out.mkdir(parents=True)
    versions = []
    if args.round != "repair":
        versions.append(("reviewed", "resolved"))
    if args.round != "first":
        versions.append(("review-repair", "formal-repair"))
    builds = out / "builds"
    ordinary = [x for x, _ in versions]
    drafts = sorted(ARMS) if args.include_drafts else []
    names = ["baseline", *ordinary, *drafts]
    run(KIT / "rebuild.py", "--out", builds, "--verus", verus, *flags,
        *(s for n in names for s in ("--arm", n)), env=env)
    binaries = {n: builds / n / "server-pg" for n in names}
    for _, name in versions:
        decision = KIT / "decisions" / name
        trial = out / "promotions" / name
        run(KIT / "promotion/reproduce.py", "--repo", REPO, "--out", trial,
            "--product-patch", decision / "source.patch", "--spec", decision / "handoff.json",
            "--intent", KIT / "protocol/intent.txt", "--verus", verus, *flags,
            env=dict(env, CARGO_TARGET_DIR=str(out / "control-target")))
        run(KIT / "materialize.py", "--run", trial / "run", "--out", builds / name,
            "--arm", name, *flags, env=dict(env, CARGO_TARGET_DIR=str(out / "product-target")))
        binaries[name] = builds / name / "server-pg"
    baseline = out / "baseline.json.gz"
    run(M / "collect.py", "--server", binaries["baseline"], "--output", baseline, env=env)
    batch = out / "batch"
    run(M / "batch.py", "--out", batch,
        *(f"{name}={binary}" for name, binary in binaries.items() if name != "baseline"), env=env)
    run(M / "facts.py", baseline, batch, env=env, save=out / "facts.json")
    run(M / "retry_cold.py", out / "retry",
        *(f"{name}={binary}" for name, binary in binaries.items() if name not in drafts),
        "--out", out / "retry.json", env=env)
    if args.tokens:
        run(M / "compare.py", "--baseline", baseline, "--out", out / "analysis.json", batch, env=env)
        run(M / "brief.py", baseline, batch, env=env, save=out / "results.md")
    data = json.loads((out / "facts.json").read_bytes())
    probe = json.loads((out / "retry.json").read_bytes())
    same = True
    for name in sorted(set(data) - {"baseline"}):
        candidate = data[name]["candidate"]
        print(name, "existing", candidate["correct_existing_of_66"], "/66",
              "gate records", candidate["explicit_failed_gate_record"], "/6",
              "matched", data[name]["matched_promotion_state"])
        same &= data[name]["matched_promotion_state"]
        if name in probe:
            value = probe[name]
            same &= value["matched_state"]
            print("  retry answers", value["correct_of_20"], "/20",
                  "denial records", value["retained_with_stderr"], "/18",
                  "cross-subject diagnostics", value["foreign_gate_visible"])
    print("Inspect all observations, including failed drafts and remaining gaps, in", out)
    compare(out, set(binaries) - {"baseline"})
    if not same:
        raise SystemExit("Observed a change in promotion outcomes")


if __name__ == "__main__":
    main()
