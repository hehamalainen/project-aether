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
import provenance
from rebuild import ARMS, BASE, KIT, REPO, checkout, digest, initial_files, manifest
from generate import git, prompt
from materialize import materialize
from transcript import restore
from gate import read, require, valid

sys.path.insert(0, str(KIT / "measurement"))
from facts import run as recorded_facts  # noqa: E402
from retry_cold import report as retry_report  # noqa: E402
from retry_probe import analyze as warm_probe  # noqa: E402

DESIGN = "2167ff2299de8927ec53b66626e895a517404f06"
PROBE = "f82ab39d6aba471e546f2ef94ceda84b86e0b24d"
P = KIT / "protocol"
M = KIT / "measurement"
R = KIT / "records"
A = R / "measurements"
OLD = (A / "initial-public", A / "revised-public")
REPEAT = R / "replication"
BUNDLE_RUN = R / "bundle-run"
REPAIRS = ("review-repair", "formal-repair")
FIRST = ("reviewed", "resolved")
PY = [sys.executable, "-B"]


def sha(path):
    return digest(path.read_bytes())


def check_inventory():
    inventory = read(R / "artifacts.json")
    for path, digest_value in inventory.items():
        require(valid(path), "invalid artifact path")
        item = KIT / path
        require(item.is_file() and item.resolve() == item and sha(item) == digest_value,
                "changed study artifact " + path)
    print(len(inventory), "input, submission, decision and evidence files match their digests")


def check_git(files):
    require(manifest(files) == read(P / "inputs.json"), "unexpected starting source")
    aliases = provenance.verify(BASE)
    require(git("rev-parse", aliases[DESIGN] + "^").decode().strip() == BASE, "wrong protocol parent")
    for revision, names in [
        (DESIGN, list(P.glob("*.txt")) + [P / x for x in ("inputs.json", "generate.py", "DESIGN.md",
                                                           "measurement-plan.md", "workload.md")]
         + [M / x for x in ("collect.py", "reference.py", "protocol.py", "local.py", "PROTOCOL.md")]),
        (PROBE, [M / "retry_probe.py", M / "RETRY.md"]),
    ]:
        for path in names:
            ref = f"{aliases[revision]}:{path.relative_to(REPO).as_posix()}"
            require(git("show", ref) == path.read_bytes(), "changed release input " + path.name)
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


def verify_controls(root, opt):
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
        for name in ("resolved", "formal-repair"):
            trial = KIT / "decisions" / name
            proof = sp.check_output([*PY, trial / "challenge.py", root / name], env=env)
            require(json.loads(proof) == read(trial / "challenge.json"), "different proof " + name)
            print(name, "local Verus and mutation results match")
    if opt.rust_tests:
        checks = KIT / "decisions/formal-repair"
        env = dict(os.environ, CARGO_PROFILE_TEST_DEBUG="0", CARGO_PROFILE_DEV_DEBUG="0",
                   CARGO_INCREMENTAL="0", CARGO_NET_OFFLINE="true")
        env.setdefault("CARGO_TARGET_DIR", str(root / "test-target"))
        env.setdefault("CARGO_HOME", str(Path.home() / ".cargo"))
        env.setdefault("RUSTUP_HOME", str(Path.home() / ".rustup"))
        env["HOME"] = str(root)
        for key in ("AETHER_HOME", "DATABASE_URL", "AETHER_DB_PATH", "AETHER_API_TOKEN", "AETHER_SERVER_URL"):
            env.pop(key, None)
        output = sp.check_output([*PY, checks / "archive_controls.py", root / "formal-repair"], env=env)

        def ordered(data):
            # Rust's parallel test runner can report simultaneous failures in either order.
            return [dict(row, failed_tests=sorted(row["failed_tests"])) for row in data]

        require(ordered(json.loads(output)) == ordered(read(checks / "archive_controls.json")),
                "archive controls differ")
        print("All five archive mutations detected and both controls passed")
        sp.run([*PY, KIT / "mutations.py", "--out", root / "tests"], check=True, env=env)
        require(read(root / "tests/results.json") == records, "different Rust test results")


def replay_tokens(root, label, baseline, batches, expected):
    detail = root / (label + ".json")
    sp.run([*PY, M / "compare.py", "--baseline", baseline, "--out", detail, *batches],
           check=True, stdout=sp.DEVNULL)
    require(read(detail) == json.loads(gzip.decompress(expected.read_bytes())), "different token results " + label)
    print(label, "exact token and case replay passed")


def check_repeat(root, observations):
    repeat = recorded_facts(REPEAT / "baseline.json.gz", [REPEAT / "batch"])
    require(repeat == read(REPEAT / "facts.json"), "changed independent readback")
    require(repeat == observations, "mismatched normalized outcomes on repeat")
    before = read(R / "promotions/resolved/summary.json")
    after = restore(REPEAT / "resolved", root / "independent")
    require(after["repo"] != before["repo"] and after["promotion"] != before["promotion"],
            "same repository in the second run")
    for field in ("feature_sha256", "intent_sha256", "binding_sha256", "verus", "http"):
        require(after[field] == before[field], "second promotion disagreed on " + field)
    # First captures of the repairs come from this replication, so count them once.
    # The unmodified server and the six earlier versions have two different captures each.
    reread = {("baseline", "reference"): REPEAT / "baseline.json.gz"}
    for record in read(REPEAT / "batch/index.json"):
        reread[record["arm"], record["client"]] = REPEAT / "batch" / record["file"]
    require(sha(reread["baseline", "reference"]) != sha(A / "baseline.json.gz"), "baseline reused")
    for folder in (*OLD, A / "repaired-public"):
        for record in read(folder / "index.json"):
            name, client = record["arm"], record["client"]
            repeated = reread[name, client]
            require((sha(repeated) == record["sha256"]) == (name in REPAIRS), "capture identity " + name)
    # A fixture failure is part of the record. It must still be rejected.
    warm = sorted((A / "retry-warm").glob("*.json.gz"))
    require(len(warm) == 5, "missing rejected fixture")
    for path in warm:
        data = json.loads(gzip.decompress(path.read_bytes()))
        try:
            warm_probe(data)
        except ValueError as exc:
            require(str(exc) == "denial did not execute", "unexpected cause of rejection")
        else:
            raise ValueError("invalid warm-cache fixture passed")
    print("All five warm-cache runs rejected by the original denial check, as recorded")
    retry = retry_report(A / "retry")
    require(set(retry) == {"baseline", *FIRST, *REPAIRS} and retry == read(A / "retry.json"),
            "retry observations changed")
    for (name, client), source in reread.items():
        meta = json.loads(gzip.decompress(source.read_bytes()))["metadata"]
        if name in retry:
            require(retry[name]["server_sha256"] == meta["server_sha256"], "retry binary mismatch")
        if name != "baseline":
            require(meta["server_sha256"] == read(REPEAT / "builds.json")[name]["server_sha256"],
                    "recompiled binary mismatch")
    print("New repository, repeated baseline and six original versions agree on normalized results")
    for name in (*FIRST, *REPAIRS):
        value = retry[name]
        print(name, "retry answers", value["correct_of_20"], "/ 20, failed gate logs",
              value["retained_with_stderr"], "/ 18, unrelated logs", value["foreign_gate_visible"])


def check_cli_and_suites(folder):
    demo = read(folder / "cli.json")
    binary = read(REPEAT / "builds.json")["formal-repair"]
    for field in ("cli_sha256", "server_sha256"):
        require(binary[field] == demo[field], "CLI trial used different binaries")
    observed = [demo[k] for k in ("denied", "accepted", "later")]
    receipts = [row["response"] for row in observed]
    require([row["head"] for row in observed] == [0, 1, 2]
            and all(row["earlier_failure_available"] for row in observed), "CLI evidence lost")
    require(len({(v["repo_id"], v["proposal_id"], v["evidence_url"]) for v in receipts}) == 1
            and receipts[0]["made_it_in"] is False
            and receipts[0]["reason"]["code"] == "gate_failed", "CLI attribution")
    first = receipts[1]["revision"]
    require(all(v["made_it_in"] is True and v["revision"]["head_sequence"] == 1
                and all(v["revision"][k] == first[k] for k in ("promotion_id", "head_id"))
                for v in receipts[1:]) and first["is_current_head"] is True
            and receipts[2]["revision"]["is_current_head"] is False, "CLI revision mismatch")
    suites = read(REPEAT / "suites.json")
    require(set(suites) == {"baseline", *REPAIRS}, "workspace test coverage")
    for record in suites.values():
        for label in ("sqlite", "postgres"):
            result = record["summary"][label]
            require(result["exit"] == result["failed"] == 0
                    and result["passed"] == len(record[label]["passed"]) > 0, "test count mismatch")
    print("CLI failure, retry and historical revision match. Workspace test inventories match.")


def check_bundle_run(root, observations):
    folder = BUNDLE_RUN
    manifest = read(folder / "manifest.json")
    commit = manifest["study_commit"]
    require(commit == "c361864ac1b87b4431c1b16083cec6367c6c35cc", "wrong replication revision")
    git("merge-base", "--is-ancestor", commit, "HEAD")
    for path in (KIT / "rebuild.py", KIT / "replicate.py",
                 KIT / "cli_demo.py", KIT / "promotion/proof-bundle.patch",
                 M / "retry_cold.py", M / "facts.py", M / "compare.py"):
        require(git("show", f"{commit}:{path.relative_to(REPO).as_posix()}") == path.read_bytes(),
                "changed clean-clone input " + path.name)
    # The original comparison exited on a changed draft test outcome. Later
    # diagnostic reporting preserves strict comparison and identifies variation.
    recorded = read(REPEAT / "draft-variation.json")
    require(recorded["patch_sha256"] == sha(KIT / "authors/google-conventional/source.patch")
            and recorded["previous"]["exit"] == 101 and recorded["bundle"]["exit"] == 0,
            "original comparison did not encounter the documented difference")
    attempts = recorded["runs"]
    require([a["trial"] for a in attempts] == list(range(1, 21))
            and sum(a["exit"] == 0 for a in attempts) == 11
            and sum(a["empty_reply_at_submission"] for a in attempts) == 7
            and sum(a["commit_503"] for a in attempts) == 3, "draft variation changed")
    print("Google conventional draft varied. 11 of 20 repeats passed. Both outcomes preserved.")
    observed = recorded_facts(folder / "baseline.json.gz", [folder / "batch"])
    require(observed == read(folder / "facts.json") == observations, "third capture outcome drift")
    trials = retry_report(folder / "retry")
    previous = read(A / "retry.json")
    require(trials == read(folder / "retry.json") == previous, "retry results disagree on repeat")
    builds = read(REPEAT / "builds.json")
    require(manifest["servers"] == {k: v["server_sha256"] for k, v in builds.items()},
            "different server inventory")
    for entry in read(folder / "batch/index.json"):
        path = folder / "batch" / entry["file"]
        meta = json.loads(gzip.decompress(path.read_bytes()))["metadata"]
        require(meta["server_sha256"] == manifest["servers"][entry["arm"]], "wrong repeated binary")
        require(sha(path) != sha(REPEAT / "batch" / entry["file"]), "reused measurements")
    baseline = folder / "baseline.json.gz"
    info = json.loads(gzip.decompress(baseline.read_bytes()))["metadata"]
    require(info["server_sha256"] == manifest["servers"]["baseline"]
            and sha(baseline) != sha(REPEAT / "baseline.json.gz"), "baseline collision")
    for name in trials:
        f = name + ".json.gz"
        require(sha(folder / "retry" / f) != sha(A / "retry" / f), "duplicate retry capture")
    for name in ("resolved", "formal-repair"):
        source = read(R / "promotions" / name / "summary.json")
        result = restore(folder / name, root / ("repeat-" + name))
        require(all(result[key] == source[key] for key in ("intent_sha256", "feature_sha256",
                    "binding_sha256", "candidate_files", "revision", "http", "verus"))
                and result["repo"] != source["repo"] and result["head"] != source["head"],
                "replication failed for " + name)
    check_cli_and_suites(folder)
    print("Clean-clone reproduction matched on all eight versions, 17 captures and five retry runs")


def check_data(root, opt):
    baseline = A / "baseline.json.gz"
    batches = [*OLD, A / "repaired-public"]
    observations = recorded_facts(baseline, batches, R / "builds")
    require(set(observations) == {"baseline", *ARMS, *FIRST, *REPAIRS}, "incomplete experiment")
    early = {k: v for k, v in observations.items() if k not in REPAIRS}
    require(early == read(A / "first-facts.json"), "first observations changed")
    require(observations == read(A / "facts.json"), "repair observations changed")
    for name in (*FIRST, *REPAIRS):
        pair = observations[name]
        result = pair["candidate"]
        print(name, result["correct_existing_of_66"], "/ 66 subject answers,",
              result["explicit_failed_gate_record"], "/ 6 failed gate records,",
              "matched decisions", pair["matched_promotion_state"])
    check_repeat(root, observations)
    check_cli_and_suites(REPEAT)
    check_bundle_run(root, observations)
    if opt.tokens:
        replay_tokens(root, "first", baseline, OLD, A / "first-analysis.json.gz")
        replay_tokens(root, "combined", baseline, batches, A / "analysis.json.gz")
        replay_tokens(root, "replication", REPEAT / "baseline.json.gz", [REPEAT / "batch"],
                      REPEAT / "analysis.json.gz")
        replay_tokens(root, "clean-clone", BUNDLE_RUN / "baseline.json.gz", [BUNDLE_RUN / "batch"],
                      BUNDLE_RUN / "analysis.json.gz")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tokens", action="store_true", help="Require cached o200k_base and tiktoken")
    parser.add_argument("--verus", type=Path, help="Re-execute draft comparison and Verus challenges")
    parser.add_argument("--verus-rustup-home", type=Path, default=os.getenv("AETHER_VERUS_RUSTUP_HOME"))
    parser.add_argument("--rust-tests", action="store_true", help="Rerun eight Rust mutations and five archive mutations")
    opt = parser.parse_args()
    os.umask(0o077)
    files = initial_files()
    check_git(files)
    authors(files)
    check_inventory()
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp).resolve()
        for name in [*ARMS, *FIRST, *REPAIRS]:
            check_source(name, root, files)
        verify_controls(root, opt)
        check_data(root, opt)
    print("Recorded experiment reproduced. The preserved failures are expected findings.")


if __name__ == "__main__":
    main()
