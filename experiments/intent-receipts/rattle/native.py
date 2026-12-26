"""Build the Rattle receipt on Linux and check the emitted proof artifacts.

The native path uses the upstream CLI. The optional VM path is for a trusted
local guest on another architecture. Never feed untrusted code to this pilot.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import stat
import subprocess as sp
import sys
import time

BUILD = "4c790561910fd0e15e2637b0293112eb0b27f6221cf14e258fe810d323552bf8"
COMPILER = "f33002fbf311d44a0c1d4df229dbcbed5bdb06e401a992fb12f615fdc35747e0"
BAZEL = "7f775b54bbec487efaf0f49ccda1d2ed02cd34f582edfdd6aeeec76e39ef585c"
INPUTS = ("BUILD.bazel", "src/main.rt", "src/wire.rt", "specs/Lib.antt",
          "proofs/Lib.antt", "proofs/Invariants.antt")
OUTPUTS = ("receipt", "receipt.theorem", "receipt.verdict")
PKG = "aether_receipt_trial"


def require(truth, text):
    if not truth:
        raise ValueError(text)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def digest(p):
    require(p.is_file() and not p.is_symlink(), f"expected regular file {p}")
    return sha(p.read_bytes())


def read(path):
    return json.loads(path.read_bytes())


def write(path, data):
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")


def sources(app):
    paths = {}
    for p in app.rglob("*"):
        require(p.resolve() == p and not p.is_symlink(), "linked Rattle input")
        if p.is_file():
            paths[p.relative_to(app).as_posix()] = digest(p)
    require(set(paths) == set(INPUTS) and paths["BUILD.bazel"] == BUILD, "unexpected Rattle package")
    return paths


def result(app, out, compiler=COMPILER):
    report = read(out / "build.json")
    require(report["exit"] == 0 and report["files"] == sources(app), "missing or stale Rattle check")
    require(report["compiler"] == compiler and report["bazel"] == BAZEL, "wrong toolchain")
    require(report["command"] == options(), "unexpected build configuration")
    require(report["log_sha256"] == digest(out / "build.log"), "changed log")
    outputs = {k: digest(out / k) for k in OUTPUTS}
    require(outputs == report["outputs"] and outputs["receipt"] == outputs["receipt.verdict"],
            "executable differs from the checked verdict")
    require((out / "receipt.theorem").stat().st_size > 0, "missing theorem")
    require(not (out / "receipt.verdict.axioms").exists() and report["axiom_file"] is False,
            "unexpected axioms")
    header = (out / "receipt").read_bytes()[:20]
    require(header[:6] == b"\x7fELF\x02\x01" and header[18:20] == b"\x3e\x00", "expected x86-64 ELF")
    return report


def options():
    return ["build", "--@rules_rust//rust/toolchain/channel=nightly",
            "--incompatible_strict_action_env", "--sandbox_default_allow_network=false",
            "--define", "checked=off", "--nokeep_going", "--jobs=2", "--color=no",
            "--curses=no", "--verbose_failures", "//" + PKG + ":receipt"]


def build(app, out, upstream, cache, bazel, compiler=COMPILER):
    """Requires an exclusive disposable Rattle tree. Keep the Bazel cache between calls."""
    require(sys.platform == "linux", "run the native toolchain on Linux")
    binary = upstream / "build/rattle"
    require(digest(binary) == compiler, "compiler differs from the configured build")
    require(digest(bazel) == BAZEL, "Bazel does not match the recorded version")
    inputs = sources(app)
    out.mkdir(parents=True, exist_ok=False)
    package = upstream / PKG
    package.mkdir(exist_ok=False)
    try:
        for path in INPUTS:
            dest = package / path
            dest.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(app / path, dest)
        require(sources(package) == inputs, "build input mismatch")
        start = time.monotonic()
        command = [str(bazel), "--ignore_all_rc_files", "--output_user_root=" + str(cache),
                   "--host_jvm_args=-Xmx1400m", *options()]
        with (out / "build.log").open("xb") as log:
            p = sp.run(command, cwd=upstream, stdin=sp.DEVNULL, stdout=log,
                       stderr=sp.STDOUT, timeout=3600)
        data = {"files": inputs, "compiler": compiler, "bazel": BAZEL, "command": options(),
                "exit": p.returncode, "log_sha256": digest(out / "build.log"),
                "seconds": round(time.monotonic() - start, 3)}
        require(sources(package) == inputs and digest(binary) == compiler, "changed build inputs")
        if p.returncode:
            write(out / "build.json", data)
            return data
        root = upstream / "bazel-bin" / PKG
        data["axiom_file"] = (root / "receipt.verdict.axioms").exists()
        for name in OUTPUTS:
            shutil.copyfile(root / name, out / name)
        (out / "receipt").chmod(stat.S_IRWXU)
        data["outputs"] = {name: digest(out / name) for name in OUTPUTS}
        write(out / "build.json", data)
        return result(app, out, compiler)
    finally:
        # Only the exclusive temporary package created by this invocation.
        shutil.rmtree(package)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", type=Path, required=True, help="Pinned upstream's rattle subdirectory")
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--bazel", type=Path, default=shutil.which("bazel"))
    parser.add_argument("--compiler-sha256", default=COMPILER)
    parser.add_argument("--app", type=Path, default=Path(__file__).resolve().parent / "port")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if not args.bazel:
        parser.error("Pass --bazel PATH to the pinned Bazel executable")
    report = build(args.app.resolve(), args.out.resolve(), args.upstream.resolve(),
                   args.cache.resolve(), args.bazel.resolve(), args.compiler_sha256)
    print(json.dumps(report, indent=2, sort_keys=True))
    sys.exit(report["exit"])


if __name__ == "__main__":
    main()
