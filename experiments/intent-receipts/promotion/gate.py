"""Required proof-bundle gate, also used to recheck exported canonical bytes offline."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

EXTENSION = "dylib" if sys.platform == "darwin" else "so"
TOOL_FILES = (
    "verus", "rust_verify", "z3", "vstd.vir", "libvstd.rlib",
    "libverus_builtin.rlib", f"libverus_builtin_macros.{EXTENSION}",
    f"libverus_state_machines_macros.{EXTENSION}",
)
NEGATIVE = b"\nvstd::prelude::verus! { proof fn aether_reject_false() { assert(false); } }\n"


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def encode(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()


def write(path: Path, value: object) -> None:
    path.write_bytes(encode(value) + b"\n")


def read(path: Path) -> dict:
    return json.loads(path.read_bytes())


def identity(verus: Path) -> str:
    return sha(encode({name: sha((verus.parent / name).read_bytes()) for name in TOOL_FILES}))


def state_hash(hashes: dict[str, str]) -> str:
    return sha(b"".join(k.encode() + b"\0" + hashes[k].encode() for k in sorted(hashes)))


def valid(path: str) -> bool:
    return len(path) <= 512 and all(
        re.fullmatch(r"[a-zA-Z0-9_-][a-zA-Z0-9._-]{0,199}", part)
        for part in path.split("/")
    )


def load_files(root: Path, paths: list[str] | dict) -> dict[str, bytes]:
    files = {}
    for name in paths:
        require(valid(name), f"invalid relative path {name}")
        path = root / name
        require(path.is_file() and path.resolve() == path, f"missing or linked {name}")
        files[name] = path.read_bytes()
    return files


def hashes(files: dict[str, bytes]) -> dict[str, str]:
    return {path: sha(data) for path, data in files.items()}


def put(root: Path, files: dict[str, bytes]) -> None:
    for name, data in files.items():
        require(valid(name), "invalid destination")
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


def check_report(report: dict, required: list[str]) -> int:
    result = report["verification-results"]
    count = result["verified"]
    require(
        type(count) is int and count > 0
        and result["success"] is True
        and result["is-verifying-entire-crate"] is True
        and result["encountered-error"] is False
        and result["encountered-vir-error"] is False
        and type(result["errors"]) is int and result["errors"] == 0,
        "Verus did not verify the whole crate",
    )
    require(bool(required) and all(isinstance(report["func-details"].get(n), dict) for n in required),
            "missing verified function")
    return count


def verify(work: Path, policy: dict, verus: Path, audit: Path) -> dict:
    entry = policy["entry"]
    output = work / "libcandidate.rlib"
    require(identity(verus) == policy["verifier"], "changed Verus toolchain")
    require(not output.exists(), "unexpected compiled library")
    argv = [
        str(verus), "--no-cheating", "--compile", "--output-json",
        "--crate-type=lib", "--crate-name", "candidate", "--edition=2021", entry,
    ]
    invocation = subprocess.run(
        argv, cwd=work, capture_output=True, timeout=180,
        env={
            "RUSTUP_HOME": os.environ["AETHER_VERUS_RUSTUP_HOME"],
            "PATH": os.environ["PATH"], "HOME": os.environ["HOME"],
        },
    )
    (audit / "verus.json").write_bytes(invocation.stdout)
    (audit / "verus.stderr").write_bytes(invocation.stderr)
    raw = (work / entry).read_bytes()
    write(audit / "invocation.json", {
        "argv": ["verus", *argv[1:]], "exit": invocation.returncode,
        "input": sha(raw), "toolchain": policy["verifier"], "report": sha(invocation.stdout),
    })
    require(invocation.returncode == 0, "Verus rejected the materialized proof")
    count = check_report(json.loads(invocation.stdout), policy["required"])
    require(output.is_file() and output.stat().st_size > 0, "missing compiled library")
    return {
        "entry": entry, "input": sha(raw), "verifier": policy["verifier"],
        "artifact": sha(output.read_bytes()), "verified": count, "report": sha(invocation.stdout),
    }


def exercise(work: Path, commands: list[list[str]], audit: Path) -> str:
    require(bool(commands), "missing test commands")
    results = []
    for i, argv in enumerate(commands):
        start = time.monotonic()
        result = subprocess.run(argv, cwd=work, capture_output=True, timeout=300)
        (audit / f"test-{i}.stdout").write_bytes(result.stdout)
        (audit / f"test-{i}.stderr").write_bytes(result.stderr)
        results.append({
            "argv": argv, "exit": result.returncode, "stdout": sha(result.stdout),
            "stderr": sha(result.stderr), "ms": round(1000 * (time.monotonic() - start)),
        })
        write(audit / "checks.json", results)
        require(result.returncode == 0, f"test command {i} failed")
    return sha((audit / "checks.json").read_bytes())


def check(run: Path, binding: str, files: dict[str, bytes], repo: str, snapshot: str,
          audit: Path, verus: Path) -> dict:
    raw = (run / "plan.json").read_bytes()
    require(sha(raw) == binding, "changed policy")
    policy = json.loads(raw)
    require(policy["version"] == 1 and valid(policy["entry"]), "unknown policy")
    require(sha((run / "intent.txt").read_bytes()) == policy["intent"], "changed intent")
    require(sha(Path(__file__).read_bytes()) == policy["gate"], "changed gate")
    actual = hashes(files)
    receipt = {
        "binding": binding, "repo": repo, "snapshot": snapshot,
        "files": actual, "state": state_hash(actual),
    }
    if actual == policy["baseline"]:
        return dict(receipt, phase="baseline")
    require(actual.keys() == policy["candidate"].keys(), "missing or unexpected path")
    context = load_files(run / "context", policy["context"])
    require(hashes(context) == policy["context"], "changed build context")
    # Only the sealed candidate or its deterministic false assertion can reach
    # a compiler. No submitted script or test runs before exact byte equality.
    entry = policy["entry"]
    if actual != policy["candidate"]:
        original = dict(files)
        require(files[entry].endswith(NEGATIVE), "unsealed candidate")
        original[entry] = files[entry][:-len(NEGATIVE)]
        require(hashes(original) == policy["candidate"], "unsealed candidate")
    with tempfile.TemporaryDirectory(prefix="verify-", dir=audit) as scratch:
        work = Path(scratch)
        put(work, context)
        put(work, files)
        proof = verify(work, policy, verus, audit)
        require(actual == policy["candidate"], "unsealed candidate")
        require(load_files(work, files) == files, "changed verifier inputs")
        proof["checks"] = exercise(work, policy["commands"], audit)
        require(load_files(work, files) == files, "tests altered the candidate")
        require(load_files(work, context) == context, "tests altered build context")
    require(sha((run / "plan.json").read_bytes()) == binding, "changed policy during gate")
    return dict(receipt, phase="feature", proof=proof)


def inspect(run: Path, binding: str, snapshot: str, audit: Path, verus: Path) -> dict:
    root = Path.cwd()
    manifest = read(root / ".aether_snapshot_manifest.json")
    paths = manifest["changed_paths"]
    require(
        manifest["mode"] == "full" and manifest["snapshot_id"] == snapshot
        and len(paths) == len(set(paths)) == manifest["file_count"],
        "inconsistent snapshot manifest",
    )
    listed = set(paths) | {".aether_crdt_state.json", ".aether_snapshot_manifest.json"}
    entries = list(root.rglob("*"))
    require(not any(p.is_symlink() for p in entries), "linked content")
    require({str(p.relative_to(root)) for p in entries if p.is_file()} == listed, "unexpected files")
    files = load_files(root, paths)
    require(
        sum(map(len, files.values())) == manifest["total_bytes"]
        and state_hash(hashes(files)) == manifest["content_hash"],
        "snapshot contents differ",
    )
    write(audit / "manifest.json", manifest)
    result = check(run, binding, files, manifest["repo_id"], snapshot, audit, verus)
    require(load_files(root, paths) == files, "snapshot changed during verification")
    return result


def main() -> None:
    run = Path(sys.argv[1]).resolve()
    snapshot = os.environ["AETHER_SNAPSHOT_ID"]
    require(re.fullmatch(r"snap_[0-9a-f]{12}", snapshot), "invalid snapshot")
    folder = run / "audit" / snapshot
    folder.mkdir()
    try:
        result = inspect(run, sys.argv[2], snapshot, folder, Path(os.environ["AETHER_BUNDLE_VERUS"]))
    except Exception as exc:
        write(folder / "decision.json", {"snapshot": snapshot, "error": str(exc)[:800]})
        raise
    write(folder / "decision.json", result)
    print(encode(result).decode())


if __name__ == "__main__":
    main()
