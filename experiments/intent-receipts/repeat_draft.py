"""Repeat the original Google conventional draft's selected Cargo tests.

Use the built draft from --include-drafts. Every attempt runs in an isolated
temporary home. Report every observation, including infrastructure errors.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import subprocess as sp
import tempfile

from rebuild import KIT, digest

ARM = "google-conventional"
TEST = ["cargo", "test", "--locked", "--manifest-path", "aether-rs/Cargo.toml",
        "--workspace", "--lib", "--bins", "receipt", "--", "--test-threads=1"]


def result(raw, code):
    text = raw.decode(errors="replace")
    matches = re.findall(r"^test (.*?) \.\.\. (ok|FAILED|ignored.*)$", text, re.M)
    return {
        "exit": code, "test_log_sha256": digest(raw),
        "passed": sorted(k for k, v in matches if v == "ok"),
        "failed": sorted(k for k, v in matches if v == "FAILED"),
        "ignored": sorted(k for k, v in matches if v.startswith("ignored")),
        "commit_503": ("crates/server/src/main.rs:2245:9" in text
                       and "left: 503" in text and "right: 200" in text),
        "empty_reply_at_submission": ("crates/server/src/main.rs:2030:22" in text
                                      and "EOF while parsing a value" in text),
    }


def signature(row):
    return {k: v for k, v in row.items() if k not in ("trial", "test_log_sha256")}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--runs", default=20, type=int)
    args = parser.parse_args()
    base = args.build.resolve(strict=True)
    source = base / "src"
    output = args.out.resolve()
    if args.runs < 1 or output.is_relative_to(KIT.parents[1]):
        parser.error("Use a positive run count and a new output directory outside the clone")
    changes = json.loads((KIT / "authors" / ARM / "changes.json").read_bytes())
    original = json.loads((KIT / "protocol/inputs.json").read_bytes())
    for name, value in {**original, **changes}.items():
        if digest((source / name).read_bytes()) != value:
            raise ValueError(f"Different source {name}")
    os.umask(0o077)
    output.mkdir(exist_ok=False, parents=True)
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("AETHER_", "PG")) and k != "DATABASE_URL"}
    env.setdefault("CARGO_HOME", str(Path.home() / ".cargo"))
    env.setdefault("RUSTUP_HOME", str(Path.home() / ".rustup"))
    env.update(CARGO_TARGET_DIR=str(base / "target"), CARGO_PROFILE_TEST_DEBUG="0",
               CARGO_PROFILE_DEV_DEBUG="0", CARGO_INCREMENTAL="0", CARGO_NET_OFFLINE="true")
    rows = []
    for trial in range(1, args.runs + 1):
        with tempfile.TemporaryDirectory() as home:
            call = sp.run(TEST, cwd=source, env=dict(env, HOME=home, TMPDIR=home), capture_output=True)
            data = call.stdout + call.stderr
            row = result(data, call.returncode)
            (output / f"run-{trial}.log").write_bytes(data)
            rows.append(dict(trial=trial, **row))
            (output / "runs.json").write_text(json.dumps(rows, indent=2, sort_keys=True) + "\n")
            print(trial, "exit", row["exit"], "passed", len(row["passed"]), "failed", row["failed"], flush=True)
    print("Successful runs", sum(x["exit"] == 0 for x in rows), "of", len(rows))
    if any((row["exit"] and not row["failed"]) or not row["passed"] for row in rows):
        raise SystemExit("Some runs did not execute the selected tests")


if __name__ == "__main__":
    main()
