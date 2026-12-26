"""Build the Aether executable from bytes read back after a protected promotion."""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess as sp

from rebuild import KIT, REPO, checkout, digest, initial_files, manifest


def materialize(run: Path, out: Path, arm="resolved") -> None:
    base = initial_files()
    if manifest(base) != json.loads((KIT / "protocol/inputs.json").read_bytes()):
        raise ValueError("unexpected baseline")
    expected = json.loads((KIT / "decisions" / arm / "changes.json").read_bytes())
    policy = json.loads((run / "plan.json").read_bytes())
    if policy["candidate"] != expected:
        raise ValueError("unexpected candidate")
    canonical = run / "canonical"
    actual = {}
    for path in canonical.rglob("*"):
        if path.is_symlink():
            raise ValueError("no symlinks in retrieved files")
        if path.is_file():
            actual[path.relative_to(canonical).as_posix()] = path.read_bytes()
    if manifest(actual) != expected:
        raise ValueError("retrieved source differs from the submitted package")
    # Include only the downloaded candidate and the unchanged Git inputs.
    checkout("baseline", out / "src", {**base, **actual})
    print(f"Matched all {len(expected)} canonical files", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", required=True, type=Path, help="Auditable promotion run directory")
    parser.add_argument("--out", required=True, type=Path, help="New directory outside the clone")
    parser.add_argument("--arm", choices=("resolved", "formal-repair"), default="resolved")
    parser.add_argument("--source-only", action="store_true")
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    out, run = args.out.resolve(), args.run.resolve()
    if out.is_relative_to(REPO) or out.exists():
        parser.error("Use a fresh directory outside the checkout")
    os.umask(0o077)
    materialize(run, out, args.arm)
    if args.source_only:
        return
    target = Path(os.environ.get("CARGO_TARGET_DIR", out / "target")).resolve()
    env = dict(os.environ, CARGO_TARGET_DIR=str(target), CARGO_INCREMENTAL="0",
               CARGO_PROFILE_DEV_DEBUG="0", CARGO_PROFILE_TEST_DEBUG="0")
    command = ["cargo", "build", "--locked", "--manifest-path", "aether-rs/Cargo.toml",
               "--no-default-features", "--features", "db-postgres", "-p", "server", "-p", "cli"]
    if args.offline:
        command.append("--offline")
    sp.run(command, cwd=out / "src", env=env, check=True)
    for name in ("server", "cli"):
        dest = out / ("server-pg" if name == "server" else name)
        shutil.copy2(target / "debug" / name, dest)
        print(dest.name, digest(dest.read_bytes()))


if __name__ == "__main__":
    main()
