"""Run the recorded full Rust workspace regression suites on fresh copies.

Requires cached locked dependencies and a local PostgreSQL installation.
Run as an ordinary user on a disposable development host.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import signal
import subprocess as sp
import sys
import tempfile

from rebuild import KIT, checkout, initial_files

sys.path.insert(0, str(KIT / "promotion"))
from runtime import database  # noqa: E402

ARMS = ("baseline", "review-repair", "formal-repair")
PG = ["--no-default-features", "--features", "db-postgres"]
TEST = ["cargo", "test", "--offline", "--locked", "--workspace", "--no-fail-fast"]
ORDER = ["--", "--test-threads=1"]


def test_names(text):
    # The frontier-cap test can emit a server log between its name and verdict.
    names = sorted(re.findall(r"^test (.*?) \.\.\. (?:[^\n]*\n)?ok$", text, flags=re.MULTILINE))
    count = sum(map(int, re.findall(r"^test result: ok\. (\d+) passed;", text, flags=re.MULTILINE)))
    if not names or count != len(names):
        raise ValueError(f"Expected {count} test names, found {len(names)}")
    return names


def run(arm, directory, source, expected, upstream_pool):
    project = directory / arm
    checkout(arm, project, source)
    rust = project / "aether-rs"
    home = directory / ("home-" + arm)
    home.mkdir()
    target = directory / "target"
    # Several integration tests locate the server relative to the workspace.
    (rust / "target").symlink_to(target, target_is_directory=True)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("AETHER_", "PG"))
           and k not in ("PYTHONPATH", "DATABASE_URL", "CODEX", "AGY")}
    env.setdefault("CARGO_HOME", str(Path.home() / ".cargo"))
    env.setdefault("RUSTUP_HOME", str(Path.home() / ".rustup"))
    env.update(HOME=str(home), AETHER_HOME=str(home / ".aether"), AETHER_HOST="127.0.0.1",
               AETHER_PG_LOOPBACK="1", CARGO_TARGET_DIR=str(target), CARGO_NET_OFFLINE="true",
               CARGO_PROFILE_DEV_DEBUG="0", CARGO_PROFILE_TEST_DEBUG="0", CARGO_INCREMENTAL="0")

    # The unmodified server defaults to 100 connections. A fresh cluster here
    # accepts 100 in total and integration tests also hold their own connections.
    env.pop("DATABASE_MAX_CONNECTIONS", None)
    if not upstream_pool:
        env["DATABASE_MAX_CONNECTIONS"] = "32"
    print("Server pool limit", env.get("DATABASE_MAX_CONNECTIONS", "upstream default"), flush=True)

    def record(label, command, **extra):
        output = directory / f"{arm}-{label}.log"
        print(arm, label, flush=True)
        with output.open("xb") as stream:
            with sp.Popen(command, cwd=rust, env={**env, **extra}, stdout=stream,
                          stderr=sp.STDOUT, start_new_session=True) as proc:
                try:
                    proc.wait()
                finally:
                    # An integration-test panic can skip the test's child-server cleanup.
                    # Restrict termination to this command's private process group.
                    try:
                        os.killpg(proc.pid, signal.SIGTERM)
                    except ProcessLookupError:
                        pass
        if proc.returncode:
            raise RuntimeError(f"{label} exited with {proc.returncode}. Inspect {output}")
        if label in ("sqlite", "postgres"):
            names = test_names(output.read_text(errors="replace"))
            if names != expected[arm][label]["passed"]:
                raise RuntimeError(f"Different passing tests. Inspect {output}")
            print(len(names), "test names match")

    record("sqlite", [*TEST, *ORDER])
    record("pg-build", ["cargo", "build", "--offline", "--locked", "-p", "server", "-p", "cli", *PG])
    with tempfile.TemporaryDirectory() as pg:
        with database(Path(pg).resolve()) as url:
            record("postgres", [*TEST, *PG, *ORDER], DATABASE_URL=url)
    if arm == "formal-repair":
        record("clippy", ["cargo", "clippy", "--offline", "--locked", "--no-deps", "--all-targets",
                          "-p", "server", "-p", "services", "-p", "models", "-p", "cli"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="New local output directory")
    parser.add_argument("--arm", action="append", choices=ARMS, help="Repeat to limit the suite")
    parser.add_argument("--upstream-pool", action="store_true",
                        help="Diagnostic run with the original pool size. May exhaust PostgreSQL connections.")
    args = parser.parse_args()
    directory = args.out.resolve()
    if directory.exists() or directory.is_relative_to(KIT.parents[1]) or os.geteuid() == 0:
        parser.error("Use a new directory outside the clone and an unprivileged user")
    os.umask(0o077)
    expected = json.loads((KIT / "records/replication/suites.json").read_bytes())
    directory.mkdir(parents=True)
    files = initial_files()
    for arm in dict.fromkeys(args.arm or ARMS):
        run(arm, directory, files, expected, args.upstream_pool)


if __name__ == "__main__":
    main()
