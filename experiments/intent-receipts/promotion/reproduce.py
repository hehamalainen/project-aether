"""Build the patched public control plane and run one local, reproducible trial."""

from __future__ import annotations

import argparse
import io
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from gate import put, require, sha, write  # noqa: E402

REVISION = "545c0ab361c03fb5bc5a5f239eded6123025560b"


def extract(repo: Path, dest: Path) -> None:
    data = subprocess.check_output(
        ["git", "-C", repo, "archive", "--format=tar", REVISION, "AGENTS.md", "aether-rs"]
    )
    dest.mkdir()
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        for member in archive:
            if member.isdir():
                continue
            require(member.isfile(), "unexpected Git archive member")
            with archive.extractfile(member) as f:
                put(dest, {member.name: f.read()})


def apply(tree: Path, patch: Path) -> None:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["GIT_CEILING_DIRECTORIES"] = str(tree.parent)
    for options in (["--check"], []):
        subprocess.run(["git", "apply", *options, patch], cwd=tree, env=env, check=True)


def fixture(out: Path, base: Path) -> tuple[Path, Path, Path]:
    """A small independently runnable check of the public promotion mechanism."""
    author, spec, intent = out / "fixture", out / "fixture.json", out / "intent.txt"
    files = {
        "aether-rs/Cargo.toml": (base / "aether-rs/Cargo.toml").read_bytes(),
        "lib.rs": b"""#[cfg(verus_keep_ghost)]
use vstd::prelude::*;

#[cfg_attr(verus_keep_ghost, verus_spec(result => ensures result == x))]
pub fn identity(x: u8) -> u8 { x }

#[cfg(test)]
mod tests;
""",
        "tests.rs": b"""#[test]
fn unchanged() {
    for x in 0..=u8::MAX {
        assert_eq!(super::identity(x), x);
    }
}
""",
    }
    put(author, files)
    intent.write_text("Check an identity function for all unsigned bytes.\n", encoding="utf-8")
    write(spec, {
        "paths": sorted(files), "entry": "lib.rs", "required": ["candidate::identity"],
        "context": [], "commands": [
            ["rustc", "--test", "--edition=2021", "lib.rs", "-o", "suite"], ["./suite"]
        ],
    })
    return author, spec, intent


def main() -> None:
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("repo", "out", "verus", "intent", "spec"):
        parser.add_argument("--" + name, type=lambda s: Path(s).resolve(),
                            required=name in {"repo", "out", "verus"})
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--smoke", action="store_true")
    mode.add_argument("--author", type=lambda s: Path(s).resolve())
    mode.add_argument("--product-patch", type=lambda s: Path(s).resolve())
    parser.add_argument("--offline", action="store_true", help="use only cached Cargo dependencies")
    parser.add_argument("--preflight-only", action="store_true", help="stop before starting PostgreSQL")
    args = parser.parse_args()
    if not args.smoke and (not args.intent or not args.spec):
        parser.error("--author and --product-patch need --spec and --intent")
    out = args.out
    out.mkdir(parents=True, exist_ok=False)
    base, control = out / "base", out / "controller"
    extract(args.repo, base)
    shutil.copytree(base, control)
    patch = HERE / "proof-bundle.patch"
    apply(control, patch)
    if args.smoke:
        author, spec, intent = fixture(out, base)
    else:
        author, spec, intent = args.author, args.spec, args.intent
        if args.product_patch:
            author = out / "product"
            shutil.copytree(base, author)
            apply(author, args.product_patch)
    target = Path(os.environ.get("CARGO_TARGET_DIR", out / "target")).resolve()
    env = {**os.environ, "CARGO_TARGET_DIR": str(target), "CARGO_INCREMENTAL": "0",
           "CARGO_PROFILE_DEV_DEBUG": "0", "CARGO_PROFILE_TEST_DEBUG": "0"}
    if args.offline:
        env["CARGO_NET_OFFLINE"] = "true"
    cargo = ["--manifest-path", control / "aether-rs/Cargo.toml", "--locked"]
    profile = ["-p", "server", "--no-default-features", "--features", "proof-bundle"]
    if not args.offline:
        subprocess.run(["cargo", "fetch", *cargo], check=True, env=env)
    env["CARGO_NET_OFFLINE"] = "true"
    subprocess.run(["cargo", "test", *cargo, "-p", "services", "--lib",
                    "--no-default-features", "--features", "db-postgres"], check=True, env=env)
    subprocess.run(["cargo", "test", *cargo, *profile, "--bin", "server"], check=True, env=env)
    subprocess.run(["cargo", "build", *cargo, *profile], check=True, env=env)
    server = out / "proof-server"
    shutil.copy2(target / "debug/server", server)
    write(out / "build.json", {
        "revision": REVISION, "patch": sha(patch.read_bytes()), "server": sha(server.read_bytes()),
        "product_patch": sha(args.product_patch.read_bytes()) if args.product_patch else None,
        "rustc": subprocess.check_output(["rustc", "-V"], text=True).strip(),
    })

    def run(action: str, *extra: str | Path) -> None:
        subprocess.run([sys.executable, "-I", "-B", HERE / "run.py", action, "--run", out / "run",
                        "--verus", args.verus, "--server", server, *extra], check=True, env=env)

    run("prepare", "--base", base, "--author", author, "--spec", spec, "--intent", intent)
    if args.preflight_only:
        run("preflight")
        return
    run("promote")
    run("audit")
    run("replay")
    print("Verified canonical files in", out / "run/canonical")


if __name__ == "__main__":
    main()
