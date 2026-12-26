"""Replay the preserved Rattle comparison. Default mode uses only Python 3.11+ and Git."""
from __future__ import annotations

import argparse
import gzip
import json
from pathlib import Path
import subprocess as sp
import sys
import tempfile

HERE = Path(__file__).resolve().parent
KIT = HERE.parent
R = HERE / "records"
OBS = R / "observations"
M = KIT / "measurement"
sys.path[:0] = [str(HERE), str(KIT), str(KIT / "promotion")]

import candidate  # noqa: E402
import cases  # noqa: E402
import challenge  # noqa: E402
import check  # noqa: E402
import counterexample  # noqa: E402
import frames  # noqa: E402
import gate  # noqa: E402
import mutate  # noqa: E402
import native  # noqa: E402
import refusal  # noqa: E402
import regression  # noqa: E402
import transcript  # noqa: E402
import boundary  # noqa: E402
from native import digest, read, require, sha  # noqa: E402

DESIGN = "d5a8257129e85b8974644ed64b574fa60af9bcf6"
FIRST = "32863e79b266f3566a7026b9ee4f2c66e89f947f"
PORT = "2d8ab705b6ebb398a022c5652cc531160be302a7"
PY = [sys.executable, "-B"]
REPO = candidate.rebuild.REPO


def unpack(path):
    with gzip.open(path, "rb") as f:
        raw = f.read(48 * 1024 * 1024)
        require(not f.read(1), "oversized evidence file")
    return json.loads(raw)


def inventory():
    index = read(R / "index.json")
    for path, expected in index.items():
        require(gate.valid(path) and (HERE / path).resolve() == HERE / path
                and digest(HERE / path) == expected, "different recorded input " + path)
    for commit, paths in [
        (DESIGN, [HERE / "DESIGN.md", HERE / "authors/launch.py", HERE / "authors/guide.json"]),
        (FIRST, sorted((HERE / "authors").glob("*-*/*"))),
        (PORT, [HERE / "FOLLOWUP.md", *(HERE / "port" / name for name in native.INPUTS)]),
    ]:
        sp.run(["git", "-C", REPO, "merge-base", "--is-ancestor", commit, "HEAD"], check=True)
        for f in paths:
            name = f.relative_to(REPO).as_posix()
            require(sp.check_output(["git", "-C", REPO, "show", f"{commit}:{name}"]) == f.read_bytes(),
                    "different historical input " + name)
    sp.run([*PY, HERE / "authors/libraries.py"], check=True, stdout=sp.DEVNULL)
    print("Git inputs, all four independent plans, patches and library results match.")


def report_ok(report, text, files):
    require(report["files"] == files and report["log_sha256"] == sha(text.encode())
            and report["compiler"] == native.COMPILER and report["bazel"] == native.BAZEL
            and report["command"] == native.options(), "changed build or diagnostics")
    if report["exit"] == 0:
        outputs = report["outputs"]
        require(set(outputs) == set(native.OUTPUTS) and outputs["receipt"] == outputs["receipt.verdict"]
                and report["axiom_file"] is False, "recorded executable and verdict differ")


def faults():
    source = native.sources(HERE / "port")
    stages = unpack(R / "implementation.json.gz")
    for key, trial in stages.items():
        report, log = trial["report"], trial["log"]
        files = {path: sha(body.encode()) for path, body in trial["files"].items()}
        require(report["files"] == files and report["log_sha256"] == sha(log.encode()), "port history")
        if key != "dev01":
            report_ok(report, log, files)
    require(stages["dev01"]["report"]["exit"] and "antt text of several lines" in stages["dev01"]["log"]
            and stages["try02"]["report"]["exit"] and "goal returns" in stages["try02"]["log"]
            and stages["try03"]["report"]["exit"] == 0 and stages["try03"]["report"]["files"] == source,
            "wrong implementation attempts")
    data = unpack(R / "faults.json.gz")
    trials = read(R / "faults.json")
    original = (HERE / "port/src/main.rt").read_text()
    paired = mutate.paired()
    for i, (trial, rust, func) in enumerate(zip(trials, paired, challenge.FUNCTIONS, strict=True), 1):
        changed = mutate.challenge(original, i)
        entry = data.pop(f"fault{i:02}")
        report, log = entry["report"], entry["log"]
        report_ok(report, log, {**source, "src/main.rt": sha(changed.encode())})
        verdict = challenge.classify(log, report["exit"], func)
        require(rust["exit"] != 0 and rust["errors"] > 0 and verdict["result"] == "proof rejected"
                and trial == {"index": i, "expected_function": func, "change": rust["change"], **verdict},
                "a compiler failure cannot count as a proof failure")
    require(not data and len(trials) == 14, "missing faults")
    print("All 14 substitutions match their recorded proof failures in Rattle and Verus.")


def replay_denial(root, label, positive):
    directory = R / label
    out = root / label
    run = out / "run"
    raw = unpack(directory / "run.json.gz")
    require(all(gate.valid(k) and isinstance(v, str) for k, v in raw.items()), "bad denial transcript")
    gate.put(run, {k: v.encode() for k, v in raw.items()})
    both = label == "drift"
    if both:
        gate.put(out / "changed", {k: v.encode() for k, v in unpack(directory / "checked.json.gz").items()
                                  if k in {"build.json", "build.log"}})
        gate.put(out, {"difference.json": (directory / "difference.json").read_bytes()})
        checked = read(out / "changed/build.json")
        report_ok(checked, (out / "changed/build.log").read_text(),
                  native.sources(run / "candidate/aether_rattle/port"))
    else:
        audit = next((run / "audit").glob("*/checks.json")).parent
        log = (audit / "test-0.stderr").read_text().partition("Traceback (most recent call last):")[0]
        report_ok(read(audit / "test-0.stdout")["build"], log,
                  native.sources(run / "candidate/aether_rattle/port"))
    actual = refusal.evidence(run, positive, both=both)
    require(actual == read(directory / "summary.json"), "wrong refusal evidence")
    rows = read(run / "postgres.json")
    rejected = {x["path"][0]: x["digest"] for x in rows["proposals"] if x["status"] == "REJECTED"}
    require(rejected == read(run / "plan.json")["candidate"], "missing rejected proposals")
    print(label, actual["rattle"]["result"], "HTTP", actual["http"], "restart revision",
          actual["revision_after_restart"])


def promotion(tmp, rust=False, program=None):
    run = tmp / "promotion"
    record = transcript.restore(R / "promotion", run)
    assembled = candidate.assemble(tmp / "control")
    plan = read(run / "plan.json")
    spec = read(tmp / "control/handoff.json")
    require(record["revision"] == 2 and record["verus"]["verified"] == 27
            and record["intent_sha256"] == digest(KIT / "protocol/intent.txt")
            and len(assembled) == 34 and plan["candidate"] == assembled
            and plan["gate"] == digest(KIT / "promotion/gate.py")
            and all(plan[k] == spec[k] for k in ("entry", "agent_id", "required", "commands")),
            "product does not match the derived package")
    base = candidate.baseline()
    for key in ("context", "baseline"):
        require(all(sha(base[f]) == expected for f, expected in plan[key].items()), "changed base")
    product = read(OBS / "product.json")
    require(product["canonical"] == assembled and product["snapshot"] == record["snapshot"], "retrieval")
    audit = read(run / "audit" / record["snapshot"] / "test-0.stdout")
    checked = unpack(R / "promotion/checked.json.gz")
    report = checked["report"]
    report_ok(report, checked["log"], native.sources(run / "canonical/aether_rattle/port"))
    require(report == audit["build"] and report["exit"] == 0 and audit["reference"] == check.PIN
            and report["outputs"]["receipt"] == product["checked_executable"], "not the same gate output")
    repeat = read(OBS / "rebuild.json")
    require(repeat["exit"] == 0 and all(report[k] == repeat[k] for k in
            ("files", "compiler", "bazel", "outputs", "command", "axiom_file")), "different rebuild")
    print("Aether accepted the 34-file package at revision 2. Restart and recorded rebuild match.")
    replay_denial(tmp, "refusal", run)
    replay_denial(tmp, "drift", run)
    changed = counterexample.explain(read(R / "drift/difference.json"))
    print(sum(changed.values()), "generated answers change solely on currentness under the weaker rule.")
    sent, wanted, stats = cases.vectors()
    core = run / "canonical" / check.CORE
    result = stats["expected_sha256"]
    require(audit["comparison"] == {**stats, "rust_sha256": result, "rattle_sha256": result},
            "different generated comparison")
    if rust:
        # Compile from the reconstructed Git inputs only after matching the known digest.
        actual = tmp / "control/source" / check.CORE
        require(digest(core) == digest(actual) == check.PIN, "unexpected Rust core")
        cases.check_run(cases.reference(tmp, actual), sent, wanted)
    if program:
        cases.check_run(program, sent, wanted)
    trace = frames.verify(OBS / "frames.json.gz", core if rust else None, program)
    require(read(OBS / "frames.json") == {**trace, "rust_sha256": trace["output_sha256"],
            "rattle_sha256": trace["output_sha256"]}, "nonmatching recorded responses")
    print(stats["cases"], "generated cases and", trace["calls"], "captured calls,",
          trace["distinct_requests"], "distinct service inputs. Output digests match.")


def experiment(tmp, tokens):
    for directory in (OBS, R / "authors/hosts"):
        data = json.loads(sp.check_output([*PY, M / "facts.py", OBS / "baseline.json.gz", directory / "batch"]))
        retry = json.loads(sp.check_output([*PY, M / "retry_cold.py", directory / "retry"]))
        require(data == read(directory / "facts.json") and retry == read(directory / "retry.json"),
                "different database observations")
        for entry in read(directory / "batch/index.json"):
            name = entry["arm"]
            meta = unpack(directory / "batch" / entry["file"])["metadata"]
            require(retry[name]["server_sha256"] == meta["server_sha256"]
                    and data[name]["matched_promotion_state"] and retry[name]["matched_state"],
                    "different product or promotion state")
        if directory == OBS:
            repaired = read(KIT / "records/replication/facts.json")["formal-repair"]
            require(data["rattle"] == repaired, "different normalized results from the repaired Rust server")
            require(retry["rattle"]["correct_of_20"] == 20
                    and retry["rattle"]["retained_with_stderr"] == 18
                    and retry["rattle"]["foreign_gate_visible"] == retry["rattle"]["early_gate_evidence"] == 0,
                    "retry mismatch")
            require(retry["rattle"]["server_sha256"] == read(OBS / "product.json")["server_sha256"],
                    "unmatched product")
    demo = read(OBS / "cli.json")
    edge = read(OBS / "boundary.json")
    boundary.verify(edge)
    require(edge["server"] == demo["server_sha256"] and all(demo[k] == read(OBS / "product.json")[k]
            for k in ("server_sha256", "cli_sha256")), "wrong executable")
    denied, accepted, later = [demo[k] for k in ("denied", "accepted", "later")]
    a, b = [v["response"]["revision"] for v in (accepted, later)]
    require([v["head"] for v in (denied, accepted, later)] == [0, 1, 2]
            and denied["response"]["reason"]["code"] == "gate_failed"
            and len({v["response"]["proposal_id"] for v in (denied, accepted, later)}) == 1
            and all(v["earlier_failure_available"] for v in (denied, accepted, later))
            and a["head_sequence"] == 1 and a["is_current_head"] and b == {**a, "is_current_head": False},
            "CLI replay")
    tests = read(OBS / "regression.json")
    for label, expected in regression.names().items():
        require(tests[label]["exit"] == 0 and tests[label]["passed"] == expected["passed"], "wrong suite")
    require(tests["clippy"]["exit"] == 0, "lint failed")
    print("Recorded PostgreSQL results match. 66/66 existing answers, 6/6 failed gates, 18/18 retry records.")
    if tokens:
        dest = tmp / "comparison.json"
        sp.run([*PY, M / "compare.py", "--baseline", OBS / "baseline.json.gz", "--out", dest,
                OBS / "batch"], check=True)
        require(read(dest) == unpack(OBS / "analysis.json.gz"), "token replay mismatch")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tokens", action="store_true", help="Recount using the pinned o200k_base tokenizer")
    parser.add_argument("--rust", action="store_true", help="Compile and execute the pinned Rust reference")
    parser.add_argument("--program", type=Path, help="Also execute this locally verified Rattle program")
    args = parser.parse_args()
    inventory()
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d).resolve()
        faults()
        promotion(tmp, args.rust, args.program.resolve() if args.program else None)
        experiment(tmp, args.tokens)
    print("Replayed the records. Use replicate.py for new proof checks and live database runs.")


if __name__ == "__main__":
    main()
