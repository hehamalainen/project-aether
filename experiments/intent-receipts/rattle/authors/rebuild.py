"""Materialize all four first submissions. Optionally test the Rust integration."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import subprocess as sp
import tempfile

import launch

g = launch.generate
HERE = launch.HERE
KIT = HERE.parents[1]
CRATES = {
    "codex-verified": ("rattle/promotion_receipt", "promotion_receipt", "codex_v"),
    "codex-conventional": ("rattle/promotion_receipt", "promotion_receipt", "codex_c"),
    "google-verified": ("rattle/receipt_decision", "receipt_decision", "google_v"),
    "google-conventional": ("crates/promotion_receipt", "promotion_receipt", "google_c"),
}


def read(path):
    return json.loads(path.read_bytes())


def check(ok, label):
    if not ok:
        raise ValueError(label)


def restore(arm: str, root: Path, files: dict[str, bytes]):
    home = HERE / arm
    state = read(home / "status.json")
    check(state["arm"] == arm and state["base"] == g.BASE, "wrong assignment")
    check(state["intent_sha256"] == g.digest((g.HERE / "intent.txt").read_bytes()), "changed intent")
    check(state["source_list_sha256"] == g.digest((g.HERE / "inputs.json").read_bytes()), "source manifest")
    prompt = (home / "prompt.txt").read_bytes()
    check(prompt == launch.prompt(arm, files).encode()
          and state["prompt_sha256"] == g.digest(prompt), "changed assignment")
    plan = (home / "first-plan.md").read_bytes()
    check(plan == (home / "PLAN.md").read_bytes() and state["plan_sha256"] == g.digest(plan)
          and state["rust_unchanged_at_capture"] and state["plan_preserved"]
          and state["start"] <= state["plan_at"] <= state["end"], "plan capture")
    check(state["exit"] == 0 and state["terminal"] in {"turn.completed", "SUCCESS"}, "author exit")
    root.mkdir(exist_ok=False, parents=True)
    for k, body in files.items():
        dest = root / k
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(body)
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["GIT_CEILING_DIRECTORIES"] = str(root.parent)
    for extra in (["--check"], []):
        sp.run(["git", "apply", "--whitespace=nowarn", *extra, home / "source.patch"], cwd=root,
               env=env, check=True)
    original = g.manifest(files)
    actual = g.manifest({str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*")
                         if p.is_file() and p.resolve() == p})
    check(all(not p.is_symlink() for p in root.rglob("*")), "unexpected symlink")
    changes = {p: actual.get(p) for p in original.keys() | actual.keys() if actual.get(p) != original.get(p)}
    check(len(changes) == state["source_changes"] and changes == read(home / "changes.json"), "source mismatch")
    for name in ("PLAN.md", "NOTES.md"):
        (root / name).write_bytes((home / name).read_bytes())
    print(arm, "matched", len(changes), "changed files", flush=True)
    return state


def inputs():
    files = g.initial_files()
    check(g.manifest(files) == read(g.HERE / "inputs.json"), "unexpected baseline")
    return files


def audit():
    files = inputs()
    with tempfile.TemporaryDirectory() as td:
        root = Path(td).resolve()
        states = [restore(a, root / a, files) for a in g.ARMS]
        check(len({s["session_hash"] for s in states}) == 4, "duplicated author record")
        check(max(s["start"] for s in states) < min(s["end"] for s in states), "sessions did not overlap")


def host(arm, root, target, full=False):
    folder = root.parent
    env = {k: v for k, v in os.environ.items() if not k.startswith(("AETHER_", "PG"))
           and k not in ("DATABASE_URL", "SQLX_OFFLINE_DIR")}
    home = folder / "runtime"
    home.mkdir()
    env.setdefault("CARGO_HOME", str(Path.home() / ".cargo"))
    env.setdefault("RUSTUP_HOME", str(Path.home() / ".rustup"))
    env.update(HOME=str(home), CARGO_INCREMENTAL="0", CARGO_PROFILE_DEV_DEBUG="0",
               CARGO_PROFILE_TEST_DEBUG="0", CARGO_NET_OFFLINE="true", CARGO_TARGET_DIR=str(target),
               RUST_TEST_THREADS="1")
    base = ["--offline", "--locked", "--manifest-path", "aether-rs/Cargo.toml"]
    report = {"arm": arm, "rustc": sp.check_output(["rustc", "-V"], text=True).strip()}
    before = g.manifest(g.current_source(root))
    for mode, args in [
        ("sqlite", ["test", *base, "--workspace", *([] if full else ["receipt"])]),
        ("postgres", ["check", *base, "-p", "server", "--no-default-features", "--features",
                      "db-postgres", "--tests"]),
    ]:
        result = sp.run(["cargo", *args], cwd=root, env=env, capture_output=True, timeout=1800)
        data = result.stdout + result.stderr
        text = data.decode(errors="replace")
        (folder / (mode + ".log")).write_bytes(data)
        check(g.manifest(g.current_source(root)) == before,
              "source changed")
        report[mode] = {
            "argv": ["cargo", *args], "exit": result.returncode, "log_sha256": g.digest(data),
            "tests": sorted(re.findall(r"^test (\S+) \.\.\. (\w+)", text, re.M)),
            "errors": re.findall(r"^error(?:\[E\d+\])?: .{1,160}", text, re.M)[:8],
        }
        print(arm, mode, "exit", result.returncode, "tests", len(report[mode]["tests"]), flush=True)
        g.write(folder / "rust.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--host", action="store_true", help="Run filtered SQLite tests and check the PG build")
    parser.add_argument("--full", action="store_true", help="Run the full SQLite suite with --host")
    args = parser.parse_args()
    out = args.out.resolve()
    if out.exists() or out.is_relative_to(g.REPO):
        parser.error("Use a new folder outside the Git checkout")
    files = inputs()
    for arm in g.ARMS:
        root = out / arm / "source"
        restore(arm, root, files)
        if args.host:
            host(arm, root, out / "target", args.full)


if __name__ == "__main__":
    main()
