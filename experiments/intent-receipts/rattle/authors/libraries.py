"""Replay each first library and the two separate minimal fixes."""
from __future__ import annotations

import argparse
import gzip
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]

import rebuild as drafts  # noqa: E402
import native  # noqa: E402

RECORDS = HERE.parent / "records/authors"
KEYS = {"codex-conventional": "draft_cc", "codex-verified": "draft_cv",
        "google-conventional": "draft_gc", "google-verified": "draft_gv"}


def targets(home):
    # Only the BUILD and its code/proof inputs are used by Bazel.
    files = drafts.inputs()
    for arm, key in KEYS.items():
        root = home / arm
        drafts.restore(arm, root, files)
        subdir, target, suffix = drafts.CRATES[arm]
        package = home / ("aether_" + suffix)
        shutil.copytree(root / "aether-rs" / subdir, package, ignore=shutil.ignore_patterns("Cargo.toml"))
        yield key, package, target, arm
        if arm.endswith("-verified"):
            copy = package.with_name(package.name + "2")
            shutil.copytree(package, copy)
            provider = arm.split("-")[0]
            env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
            env["GIT_CEILING_DIRECTORIES"] = str(copy.parent)
            sp.run(["git", "apply", HERE / f"{provider}-fix.patch"], cwd=copy, env=env, check=True)
            yield "retry_" + key[-2:] + "1", copy, target, arm


def manifest(tree):
    return {f.relative_to(tree).as_posix(): native.digest(f) for f in tree.rglob("*") if f.is_file()}


def validate(key, text, code, package, name):
    if key == "draft_cv":
        native.require(code == 1 and "error: expected one import in antt" in text, "import failure")
        return "invalid import"
    if key == "draft_gv":
        native.require(code == 1 and text.count("is already a name of this module") == 3, "name collisions")
        return "three name collisions"
    native.require(code == 0 and "Build completed successfully" in text
                   and f"{package}/{name}.typing" in text, "library check failed")
    return "library built"


def review(archive=RECORDS):
    data = json.loads(gzip.decompress((archive / "libraries.json.gz").read_bytes()))
    drafts.audit()
    summary = {}
    with tempfile.TemporaryDirectory() as d:
        for key, tree, name, arm in targets(Path(d).resolve()):
            entry = data.pop(key)
            report, log = entry["outcome"], entry["log"]
            native.require(native.sha(log.encode()) == report["log_sha256"] and report["files"] == manifest(tree),
                           "library source or log mismatch")
            native.require(report["command"][4:] == [*native.options()[:-1], f"//{tree.name}:{name}"]
                           and tree.name == "aether_" + report["crate"] and report["name"] == name,
                           "wrong build")
            row = summary.setdefault(arm, {})
            row["repair" if key.startswith("retry") else "first"] = validate(
                key, log, report["exit"], tree.name, name)
            host = native.read(archive / (arm + ".json"))
            tests = host["sqlite"]["tests"]
            native.require(host["arm"] == arm and tests and all(s == "ok" for _, s in tests)
                           and all(host[p]["exit"] == 0 for p in ("sqlite", "postgres")), "host test failure")
            row["rust_tests"] = len(tests)
        native.require(not data, "unexpected library record")
    return summary


def build(upstream, cache, bazel, compiler, out):
    native.require(sys.platform == "linux", "run the compiler on Linux")
    native.require(native.digest(upstream / "build/rattle") == compiler
                   and native.digest(bazel) == native.BAZEL, "wrong toolchain")
    out.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory() as d:
        for key, tree, name, _ in targets(Path(d).resolve()):
            dest = upstream / tree.name
            dest.mkdir(exist_ok=False)
            try:
                shutil.copytree(tree, dest, dirs_exist_ok=True)
                cmd = [bazel, "--ignore_all_rc_files", "--output_user_root=" + str(cache),
                       "--host_jvm_args=-Xmx1400m", *native.options()[:-1], f"//{tree.name}:{name}"]
                log = out / (key + ".log")
                with log.open("xb") as f:
                    p = sp.run(cmd, cwd=upstream, stdout=f, stderr=sp.STDOUT, timeout=3600)
                print(key, validate(key, log.read_text(), p.returncode, tree.name, name), flush=True)
            finally:
                shutil.rmtree(dest)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--config", type=Path, help="Local Linux toolchain configuration")
    cli.add_argument("--out", type=Path)
    opt = cli.parse_args()
    print(json.dumps(review(), sort_keys=True, indent=2))
    if opt.config:
        cfg = native.read(opt.config)
        if not opt.out or "queue" in cfg:
            cli.error("Use --out and a native Linux configuration")
        build(*(Path(cfg[k]).resolve() for k in ("upstream", "cache", "bazel")),
              cfg["compiler"], opt.out.resolve())
