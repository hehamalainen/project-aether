"""Assemble the matched port from the original repaired patch and the files here."""
from __future__ import annotations

import argparse
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
KIT = HERE.parent
sys.path[:0] = [str(HERE), str(KIT)]

import check  # noqa: E402
import mutate  # noqa: E402
import native  # noqa: E402
import rebuild  # noqa: E402

ARM = "formal-repair"
BASE = KIT / "decisions" / ARM
SOURCES = ("cases.py", "check.py", "native.py", "reference.rs", "transport.py")
ADAPTER = "aether-rs/crates/services/src/receipt_rattle.rs"
CRATE = "aether_rattle"
COMMAND = ["python3", "-I", "-B", f"{CRATE}/check.py"]


def baseline():
    files = rebuild.initial_files()
    native.require(rebuild.manifest(files) == native.read(KIT / "protocol/inputs.json"), "baseline")
    return files


def assemble(out, *, fault=None):
    if out.resolve().is_relative_to(rebuild.REPO):
        raise ValueError("use a new work folder outside the checkout")
    tree = out / "source"
    rebuild.checkout(ARM, tree, baseline())
    rebuild.apply(tree, HERE / "integration.patch")
    shutil.copyfile(HERE / "receipt_rattle.rs", tree / ADAPTER)
    pkg = tree / CRATE
    native.sources(HERE / "port")
    shutil.copytree(HERE / "port", pkg / "port")
    if fault is not None:
        main = pkg / "port/src/main.rt"
        main.write_text(mutate.challenge(main.read_text(), fault))
    for file in SOURCES:
        shutil.copyfile(HERE / file, pkg / file)
    spec = native.read(BASE / "handoff.json")
    spec["agent_id"] = "codex-rattle-port"
    spec["paths"] = sorted([*spec["paths"], ADAPTER,
                            *(f"{CRATE}/{f}" for f in SOURCES),
                            *(f"{CRATE}/port/{f}" for f in native.INPUTS)])
    spec["commands"].insert(0, COMMAND)
    manifest = {f: native.digest(tree / f) for f in spec["paths"]}
    native.require(manifest[check.CORE] == check.PIN, "wrong Rust core")
    native.write(out / "changes.json", manifest)
    native.write(out / "handoff.json", spec)
    return manifest


def materialize(run, out, expected):
    policy = native.read(run / "plan.json")
    canonical = run / "canonical"
    actual = {}
    for p in canonical.rglob("*"):
        native.require(not p.is_symlink(), "linked file")
        if p.is_file():
            actual[p.relative_to(canonical).as_posix()] = p.read_bytes()
    native.require(rebuild.manifest(actual) == expected == policy["candidate"], "unexpected canonical files")
    rebuild.checkout("baseline", out / "src", {**baseline(), **actual})
    return out / "src"


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    opt = cli.parse_args()
    print("assembled", len(assemble(opt.out.resolve())), "files")
