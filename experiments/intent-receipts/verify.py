"""Replay Aether's receipt case study from a full Git checkout.

By default use only Git and the Python standard library. The optional switches
add the tokenizer, an independent local Verus replay and actual Rust tests.
No CLI model, cloud account, service or existing database is used.
"""
from __future__ import annotations

import argparse
import gzip
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile

import rebuild
from rebuild import ARMS, BASE, KIT, REPO, checkout, digest, initial_files, manifest
from generate import git, prompt
from materialize import materialize
from transcript import restore
from gate import read, require, valid

sys.path.insert(0, str(KIT / "measurement"))
from facts import run as recorded_facts  # noqa: E402
from retry_probe import report as retry_report  # noqa: E402

DESIGN = "2167ff2299de8927ec53b66626e895a517404f06"
PROBE = "f82ab39d6aba471e546f2ef94ceda84b86e0b24d"
P = KIT / "protocol"
M = KIT / "measurement"
R = KIT / "records"
A = R / "measurements"
OLD = (A / "initial-public", A / "revised-public")
REPAIRS = ("review-repair", "formal-repair")
FIRST = ("reviewed", "resolved")
PY = [sys.executable, "-B"]


def sha(path):
    return digest(path.read_bytes())


def check_git(files):
    require(manifest(files) == read(P / "inputs.json"), "unexpected starting source")
    require(git("rev-parse", DESIGN + "^").decode().strip() == BASE, "wrong protocol parent")
    for revision, names in [
        (DESIGN, list(P.glob("*.txt")) + [P / x for x in ("inputs.json", "DESIGN.md",
                                                           "measurement-plan.md", "workload.md")]
         + [M / x for x in ("collect.py", "reference.py", "protocol.py", "local.py", "PROTOCOL.md")]),
        (PROBE, [M / "retry_probe.py", M / "RETRY.md"]),
    ]:
        git("merge-base", "--is-ancestor", revision, "HEAD")
        for path in names:
            require(git("show", f"{revision}:{path.relative_to(REPO).as_posix()}") == path.read_bytes(),
                    "drift in frozen file " + path.name)
    # The release launcher rejects all home Library output on this host.
    # Preserve the exact study launcher in the pre-generation commit.
    generator = P / "generate.py"
    source = git("show", f"{DESIGN}:{generator.relative_to(REPO).as_posix()}")
    require(digest(source) == "5f423dcf2b0b882cde6fecb62af00b512cbaf3f59b5e0e74603c736b702da628",
            "different original launcher")
    old, new = source.splitlines(), generator.read_bytes().splitlines()
    edits = [(x, y) for x, y in zip(old, new, strict=True) if x != y]
    require(len(edits) == 1 and edits[0][0].startswith(b"    if root.is_relative_to(REPO)")
            and edits[0][1].startswith(b"    if root.is_relative_to(REPO)"), "changed launcher")
    print(f"Git baseline {BASE[:12]} and {len(files)} source inputs match")


def authors(files):
    changes, starts, ends, sessions = [], [], [], set()
    for arm in ARMS:
        folder = KIT / "authors" / arm
        result = read(folder / "status.json")
        events = read(folder / "events-summary.json")
        require(result["arm"] == arm and result["base"] == BASE, "identity " + arm)
        require(sha(P / "intent.txt") == result["intent_sha256"]
                and sha(P / "inputs.json") == result["source_list_sha256"]
                and sha(folder / "prompt.txt") == result["prompt_sha256"]
                and prompt(arm, files).encode() == (folder / "prompt.txt").read_bytes(),
                "unexpected author prompt " + arm)
        first = sha(folder / "first-plan.md")
        same = first == sha(folder / "PLAN.md")
        require(result["start"] <= result["plan_at"] <= result["end"]
                and result["rust_unchanged_at_capture"] is True
                and result["plan_preserved"] is same and first == result["plan_sha256"]
                and result["source_changes"] == len(read(folder / "changes.json"))
                and result["usage"] == events["terminal_usage"], "inconsistent run " + arm)
        if not same:
            changes.append(arm)
        starts.append(result["start"])
        ends.append(result["end"])
        sessions.add(result["session_hash"])
    require(max(starts) < min(ends) and len(sessions) == 4 and changes == ["codex-verified"],
            "unexpected time overlap or plan revisions")
    print("4 prompts and observed plans match. Retained plan revision in", *changes)


def check_source(name, root, files):
    folder = KIT / ("authors" if name in ARMS else "decisions") / name
    build = read(R / "builds" / (name + ".json"))
    require(build["base"] == BASE and build["name"] == name
            and build["patch_sha256"] == sha(folder / "source.patch"), "build mismatch " + name)
    checkout(name, root / name, files)
    if name in rebuild.PROOFS:
        status = build["verus_report"]["verification-results"]
        require(status["success"] == build["proof"]["success"]
                and status["verified"] == build["proof"]["verified"]
                and status["success"] == (build["proof"]["exit"] == 0), "draft verifier outcome")
    if name not in ("resolved", "formal-repair"):
        return
    archive = R / "promotions" / name
    run = root / (name + "-transcript")
    result = restore(archive, run)
    plan = read(run / "plan.json")
    spec = read(folder / "handoff.json")
    control = read(archive / "build.json")
    require(control["revision"] == BASE and control["server"] == plan["server"]
            and sha(KIT / "promotion/proof-bundle.patch") == control["patch"]
            and sha(KIT / "promotion/gate.py") == plan["gate"]
            and sha(folder / "source.patch") == control["product_patch"]
            and sha(folder / "SPEC.md") == sha(root / name / "SPEC.md")
            and result["intent_sha256"] == sha(P / "intent.txt"), "controller, spec or intent mismatch")
    require(set(spec["paths"]) == set(plan["candidate"])
            and all(plan[k] == spec[k] for k in ("entry", "required", "commands")), "handoff mismatch")
    for section in ("context", "baseline"):
        for path in plan[section]:
            require(valid(path) and files[path] == (run / section / path).read_bytes(),
                    "incorrect Git input " + path)
    copy = root / (name + "-restored")
    materialize(run, copy, name)
    require(all((copy / "src" / p).read_bytes() == (root / name / p).read_bytes()
                for p in set(files) | set(plan["candidate"])), "source mismatch after restart")
    print(name, "revision", result["revision"], result["head"], "Verus recorded",
          result["verus"]["verified"], "verified, controls and cold readback match")


def verify_controls(root, opt, paired):
    directory = KIT / "decisions/resolved"
    records = read(R / "mutations.json")
    controls = read(directory / "challenge.json")
    original = (root / "resolved/aether-rs/crates/services/src/receipt_core.rs").read_text()
    for case, verdict in zip(controls, records["variants"], strict=True):
        before, after = case["before"], case["after"]
        require(not before or original.count(before) == 1, "ambiguous mutation")
        edited = original.replace(before, after)
        require(verdict["core_sha256"] == digest(edited.encode())
                and case["change"] == verdict["change"]
                and (case["exit"], case["errors"]) == (verdict["verus_exit"], verdict["verus_errors"])
                and len(verdict["failed"]) + verdict["passed"] == len(records["tests"])
                and set(verdict["failed"]) <= set(records["tests"]), "unpaired mutation")
    variants = records["variants"][1:]
    print("Recorded mutation detections, Rust", sum(bool(v["failed"]) for v in variants),
          "Verus", sum(v["verus_errors"] > 0 for v in variants), "out of", len(variants))
    if opt.verus:
        compared = sp.check_output([*PY, directory / "compare.py", root / "codex-verified",
                                    root / "google-verified"])
        require(json.loads(compared) == read(directory / "disagreements.json"), "draft disagreement")
        env = dict(os.environ, VERUS=str(opt.verus.resolve(strict=True)))
        if opt.verus_rustup_home:
            env["RUSTUP_HOME"] = str(opt.verus_rustup_home.resolve(strict=True))
        for name in (["resolved", "formal-repair"] if paired else ["resolved"]):
            trial = KIT / "decisions" / name
            proof = sp.check_output([*PY, trial / "challenge.py", root / name], env=env)
            require(json.loads(proof) == read(trial / "challenge.json"), "different proof " + name)
            print(name, "local Verus and mutation results match")
    if opt.rust_tests:
        if paired:
            checks = KIT / "decisions/formal-repair"
            env = dict(os.environ, CARGO_PROFILE_TEST_DEBUG="0", CARGO_PROFILE_DEV_DEBUG="0",
                       CARGO_INCREMENTAL="0", CARGO_NET_OFFLINE="true")
            env.setdefault("CARGO_TARGET_DIR", str(root / "test-target"))
            env.setdefault("CARGO_HOME", str(Path.home() / ".cargo"))
            env.setdefault("RUSTUP_HOME", str(Path.home() / ".rustup"))
            env["HOME"] = str(root)
            output = sp.check_output([*PY, checks / "archive_controls.py", root / "formal-repair"], env=env)
            require(json.loads(output) == read(checks / "archive_controls.json"), "archive controls differ")
        sp.run([*PY, KIT / "mutations.py", "--out", root / "tests"], check=True)
        require(read(root / "tests/results.json") == records, "different Rust test results")


def check_data(root, opt, paired):
    baseline = A / "baseline.json.gz"
    batches = list(OLD)
    if paired:
        batches.append(A / "repaired-public")
    observations = recorded_facts(baseline, batches, R / "builds")
    early = {k: v for k, v in observations.items() if k not in REPAIRS}
    require(early == read(A / "first-facts.json"), "first observations changed")
    if paired:
        require(observations == read(A / "facts.json"), "repair observations changed")
        retry = retry_report(A / "retry")
        require(retry == read(A / "retry.json"), "retry observations changed")
        for name, result in retry.items():
            if name != "baseline":
                require(result["server_sha256"] == read(R / "builds" / (name + ".json"))["server_sha256"],
                        "retry binary mismatch")
    for name in (*FIRST, *(REPAIRS if paired else ())):
        pair = observations[name]
        result = pair["candidate"]
        print(name, result["correct_existing_of_66"], "/ 66 subject answers,",
              result["explicit_failed_gate_record"], "/ 6 failed gate records,",
              "matched decisions", pair["matched_promotion_state"])
    if opt.tokens:
        detail = root / "computed.json"
        sp.run([*PY, M / "compare.py", "--baseline", baseline, "--out", detail, *batches],
               check=True, stdout=sp.DEVNULL)
        expected = "analysis.json.gz" if paired else "first-analysis.json.gz"
        require(read(detail) == json.loads(gzip.decompress((A / expected).read_bytes())),
                "different case or token results")
        print("Exact tokenizer replay passed for all recorded responses")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tokens", action="store_true", help="Require cached o200k_base and tiktoken")
    parser.add_argument("--verus", type=Path, help="Re-execute draft comparison and Verus challenges")
    parser.add_argument("--verus-rustup-home", type=Path, default=os.getenv("AETHER_VERUS_RUSTUP_HOME"))
    parser.add_argument("--rust-tests", action="store_true", help="Rerun the eight Rust mutations")
    opt = parser.parse_args()
    os.umask(0o077)
    files = initial_files()
    check_git(files)
    authors(files)
    paired = (A / "repaired-public").is_dir()
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp).resolve()
        for name in [*ARMS, *FIRST, *(REPAIRS if paired else ())]:
            check_source(name, root, files)
        verify_controls(root, opt, paired)
        check_data(root, opt, paired)
    print("Recorded experiment reproduced. The preserved failures are expected findings.")


if __name__ == "__main__":
    main()
