"""Rebuild original submissions from Git. Do not repair or discard failed drafts."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess as sp
import sys

KIT = Path(__file__).resolve().parent
sys.path.insert(0, str(KIT / "protocol"))
from generate import ARMS, BASE, REPO, digest, initial_files, manifest, write  # noqa: E402

PROOFS = {
    "codex-verified": "aether-rs/crates/services/src/promotion_receipt_verus.rs",
    "google-verified": "aether-rs/crates/services/verus/receipt_verify.rs",
}
CASES = ("baseline", *ARMS, "reviewed", "resolved", "review-repair", "formal-repair")


def apply(tree: Path, patch: Path) -> None:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["GIT_CEILING_DIRECTORIES"] = str(tree.parent)
    for flags in (["--check"], []):
        sp.run(
            ["git", "apply", "--whitespace=nowarn", *flags, patch.resolve()],
            cwd=tree,
            env=env,
            check=True,
        )


def checkout(name, root, files):
    root.mkdir(exist_ok=False, parents=True)
    for path, data in files.items():
        dest = root / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
    if name == "baseline":
        return
    folder = KIT / ("authors" if name in ARMS else "decisions") / name
    apply(root, folder / "source.patch")
    changes = json.loads((folder / "changes.json").read_bytes())
    original = manifest(files)
    actual = {}
    for path in root.rglob("*"):
        if path.is_symlink():
            raise ValueError(f"Unexpected symlink {path}")
        if path.is_file():
            actual[str(path.relative_to(root))] = digest(path.read_bytes())
    diff = {
        k: actual.get(k) for k in set(original) | set(actual) if actual.get(k) != original.get(k)
    }
    if diff != changes:
        raise ValueError(f"{name} patch failed to reproduce the recorded source")
    if name in ARMS:
        for path in ("PLAN.md", "NOTES.md"):
            shutil.copyfile(folder / path, root / path)


def build(name, files, opt):
    home = opt.out / name
    checkout(name, home / "src", files)
    root = home / "src"
    if opt.source_only:
        print(name, "source matches", flush=True)
        return
    env = dict(
        os.environ,
        CARGO_PROFILE_DEV_DEBUG="0",
        CARGO_PROFILE_TEST_DEBUG="0",
        CARGO_INCREMENTAL="0",
        CARGO_TARGET_DIR=str(home / "target"),
    )
    # Some product tests write disposable snapshots relative to HOME.
    # Isolate that state but keep the caller's dependency and compiler caches.
    (home / "runtime").mkdir()
    env.setdefault("CARGO_HOME", str(Path.home() / ".cargo"))
    env.setdefault("RUSTUP_HOME", str(Path.home() / ".rustup"))
    env["HOME"] = str(home / "runtime")
    for key in ("AETHER_HOME", "DATABASE_URL", "AETHER_DB_PATH", "AETHER_API_TOKEN", "AETHER_SERVER_URL"):
        env.pop(key, None)
    if opt.offline:
        env["CARGO_NET_OFFLINE"] = "true"
    else:
        env.pop("CARGO_NET_OFFLINE", None)
    result = {
        "name": name,
        "base": BASE,
        "rustc": sp.check_output(["rustc", "-V"], text=True).strip(),
    }

    def record(label, args, settings=env, jsonout=False):
        print(name, label, flush=True)
        cp = sp.run(args, cwd=root, env=settings, capture_output=True, timeout=1200)
        data = (cp.stdout + cp.stderr).decode(errors="replace")
        (home / (label + ".log")).write_text(data)
        summary = {"exit": cp.returncode}
        if jsonout:
            (home / "verus.json").write_bytes(cp.stdout)
            try:
                stats = json.loads(cp.stdout)["verification-results"]
                for key in ("success", "errors", "verified", "is-verifying-entire-crate"):
                    summary[key] = stats.get(key)
            except (ValueError, KeyError):
                summary["success"] = False
        if label == "tests":
            for key in ("passed", "failed", "ignored"):
                summary[key] = sum(
                    map(int, re.findall(r"^test result: .*?\b(\d+) " + key, data, re.M))
                )
        result[label] = summary
        write(home / "checks.json", result)
        print(name, label, summary, flush=True)
        return cp.returncode == 0

    if name in PROOFS and opt.verus:
        ver_env = dict(env)
        if opt.verus_rustup_home:
            ver_env["RUSTUP_HOME"] = str(opt.verus_rustup_home.resolve())
        record(
            "proof",
            [str(opt.verus.resolve()), "--no-cheating", "--output-json", PROOFS[name]],
            ver_env,
            True,
        )
    cargo = [
        "cargo",
        "build",
        "--locked",
        "--manifest-path",
        "aether-rs/Cargo.toml",
        "-p",
        "server",
    ]
    for label, flags in (
        ("pg", ["--no-default-features", "--features", "db-postgres"]),
        ("sqlite", []),
    ):
        if record(label, [*cargo, *flags]):
            shutil.copy2(home / "target/debug/server", home / ("server-" + label))
    record(
        "tests",
        [
            "cargo",
            "test",
            "--locked",
            "--manifest-path",
            "aether-rs/Cargo.toml",
            "--workspace",
            "--lib",
            "--bins",
            "receipt",
            "--",
            "--test-threads=1",
        ],
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="New local directory")
    parser.add_argument(
        "--arm", action="append", choices=CASES, help="Repeat to select more than one"
    )
    parser.add_argument("--offline", action="store_true", help="Require a populated Cargo cache")
    parser.add_argument("--source-only", action="store_true")
    parser.add_argument(
        "--verus", type=Path, help="Independently verify the submitted first drafts"
    )
    parser.add_argument(
        "--verus-rustup-home", type=Path, default=os.environ.get("AETHER_VERUS_RUSTUP_HOME")
    )
    opt = parser.parse_args()
    opt.out = opt.out.resolve()
    if (
        opt.out.is_relative_to(REPO)
        or (Path.home() / "Library") in opt.out.parents
        or "CloudDocs" in str(opt.out)
    ):
        parser.error("Choose a local directory outside the clone")
    os.umask(0o077)
    opt.out.mkdir(exist_ok=False, parents=True)
    files = initial_files()
    if manifest(files) != json.loads((KIT / "protocol/inputs.json").read_bytes()):
        raise ValueError("unexpected baseline")
    for name in opt.arm or ("baseline", *ARMS):
        build(name, files, opt)
    if not opt.source_only:
        print("Collection finished. Inspect each checks.json. A failed submission is retained.")


if __name__ == "__main__":
    main()
