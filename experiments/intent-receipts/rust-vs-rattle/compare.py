"""Replay a matched rule change against the published Aether receipt experiment.

Only temporary Rust sources change. No submission is made to an Aether server.
With --verus, recheck all Rust variants. Use --rust to also run the Rust reference.
Without flags, recompute the expected outputs and audit the saved results with Python and Git.
"""
from __future__ import annotations

import argparse
from collections import Counter
import difflib
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess as sp
import sys
import tempfile
from types import ModuleType
import zipfile

REV = "8b4e89f020efd09dd8a333f320e1752d13eb4ee0"
HERE = Path(__file__).resolve().parent
CORE = Path("aether-rs/crates/services/src/receipt_core.rs")
ENTRY = CORE.with_name("receipt_verus.rs")
VERUS = ["--no-cheating", "--compile", "--output-json", "--crate-type=lib",
         "--crate-name", "candidate", "--edition=2021", str(ENTRY)]
EDITS = {
    "receipt-code": ("same_id(id, &promotion.to_head_id) && sequence == promotion.to_head_sequence",
                     "same_id(id, &promotion.to_head_id)"),
    "flags-code": ("same_id(id, row_id) && sequence == row_sequence", "same_id(id, row_id)"),
    "receipt-contract": ("id@ == promotion.to_head_id@ && sequence == promotion.to_head_sequence",
                         "id@ == promotion.to_head_id@"),
    "flags-contract": ("id@ == row_id@ && sequence == row_sequence", "id@ == row_id@"),
    "selection-contract": ("id@ == rev.promotion.to_head_id@\n"
                           "                        && head.1 == rev.promotion.to_head_sequence",
                           "id@ == rev.promotion.to_head_id@"),
}
VARIANTS = {
    "original": (),
    "published_rust_fault": ("receipt-code",),
    "both_code_paths": ("receipt-code", "flags-code"),
    "local_contracts_changed": tuple(EDITS)[:-1],
    "all_contracts_changed": tuple(EDITS),
}


def require(ok: bool, label: str) -> None:
    if not ok:
        raise ValueError(label)


def read(path: Path) -> dict | list:
    return json.loads(path.read_bytes())


def sha(data: bytes | bytearray) -> str:
    return hashlib.sha256(data).hexdigest()


def changed(core: bytes, names: tuple[str, ...]) -> bytes:
    text = core.decode("utf-8")
    for name in names:
        old, new = EDITS[name]
        require(text.count(old) == 1, f"ambiguous substitution for {name}")
        text = text.replace(old, new)
    return text.encode("utf-8")


def prove(folder: Path, verus: Path, toolchain: str | None) -> tuple[dict, str]:
    env = dict(os.environ)
    if toolchain:
        env["RUSTUP_HOME"] = str(Path(toolchain).resolve(strict=True))
    result = sp.run([verus, *VERUS], capture_output=True, cwd=folder, env=env, timeout=120)
    report = json.loads(result.stdout)["verification-results"]
    errors = result.stderr.decode("utf-8")
    require(result.returncode in (0, 1) and not report["encountered-vir-error"] and report["is-verifying-entire-crate"],
            "unsupported verifier outcome")
    if result.returncode:
        require(not report["success"] and report["errors"] > 0
                and "postcondition not satisfied" in errors, "invalid negative control")
    else:
        require(report["success"] and report["errors"] == 0 and report["verified"] == 27,
                "incomplete positive control")
    return {"exit": result.returncode, "verified": report["verified"], "errors": report["errors"],
            "success": report["success"]}, errors


def measure(binary: Path, cases: ModuleType, sent: bytes, wanted: bytes, witness: dict) -> dict:
    output = sp.run([binary], input=sent, check=True, stdout=sp.PIPE, timeout=120).stdout
    answer = sp.check_output([binary], input=bytes.fromhex(witness["request"]), timeout=30)
    require(len(output) == len(wanted), "length mismatch")
    index = 0
    families = {}
    for family, (payload, old) in cases.families():
        result = output[index:index + len(old)]
        require(old == wanted[index:index + len(old)], "oracle output changed")
        if old != result:
            bit = 0 if payload[0] == 2 else 8
            require(old[bit] == 0 and result[bit] == 1
                    and old[:bit] + b"\x01" + old[bit + 1:] == result, "unexpected behavior change")
            families[family] = families.get(family, 0) + 1
        index += len(old)
    require(index == len(wanted), "short data")
    return {"changed": sum(families.values()), "by_family": families,
            "answer_hex": answer.hex(), "output_sha256": sha(output)}


def measurements(src: Path, port: Path) -> dict:
    """Report counters separately for each provider."""
    authors = {}
    for language, root in (("Rust", src), ("Rattle", port)):
        table = {}
        for agent in ("codex", "google"):
            for method in ("conventional", "verified"):
                name = f"{agent}-{method}"
                info = read(root / "authors" / name / "status.json")
                require(info["intent_sha256"] == sha((src / "protocol/intent.txt").read_bytes()),
                        "different author intent")
                table[name] = {"elapsed_seconds": round(info["end"] - info["start"]),
                               "provider_output_tokens": info["usage"]["output_tokens"]}
        authors[language] = table
    faults = read(src / "decisions/formal-repair/challenge.json")[1:]
    other = read(port / "records/faults.json")
    require([f["change"] for f in faults] == [f["change"] for f in other]
            and len(faults) == 14 and all(f["exit"] != 0 and f["errors"] for f in faults)
            and all(f["result"] == "proof rejected" for f in other), "different fault records")
    rust = src / "records/replication"
    hybrid = port / "records/observations"
    suites = read(rust / "suites.json")["formal-repair"]
    tests = read(hybrid / "regression.json")
    summary = {}
    for label, base, key, suite, filename, retry_dir in (
        ("Rust", rust, "formal-repair", suites, "RESULTS.md", src / "records/measurements"),
        ("Rattle", hybrid, "rattle", tests, "results.md", hybrid),
    ):
        facts = read(base / "facts.json")[key]
        retry = read(retry_dir / "retry.json")[key]
        require(facts["matched_promotion_state"] and retry["matched_state"], "state mismatch")
        row = next(line for line in (base / filename).read_text(encoding="utf-8").splitlines()
                   if line.startswith("| " + key + " | 66/66 |"))
        columns = [field.strip() for field in row.strip("|").split("|")]
        counts = [int(x.replace(",", "")) for x in columns[2:5]]
        require(f"{(1 - counts[1] / counts[0]) * 100:.2f}%" == columns[5], "token arithmetic")
        summary[label] = {
            "status_or_revision": facts["candidate"]["correct_existing_of_66"],
            "failed_gate_records": facts["candidate"]["explicit_failed_gate_record"],
            "retry_answers": retry["correct_of_20"], "retry_diagnostics": retry["retained_with_stderr"],
            "list_response_tokens": counts[0], "receipt_response_tokens": counts[1],
            "filtered_tokens": counts[2], "decrease": columns[5],
            "sqlite_tests": len(suite["sqlite"]["passed"]), "postgres_tests": len(suite["postgres"]["passed"]),
        }
    for db in ("sqlite", "postgres"):
        extra = set(tests[db]["passed"]) - set(suites[db]["passed"])
        require(extra == {"receipt_rattle::tests::rejects_invalid_receipt_frames"}
                and set(suites[db]["passed"]).issubset(tests[db]["passed"]), "different test suites")
    return {"first_drafts": authors, "product": summary, "paired_faults": len(faults)}


# Verus reports these source positions in the pinned receipt_core.rs.
# Distinguish a semantic rejection from a compiler or tool failure.
FAILED_AT = {
    "original": (),
    "published_rust_fault": (319,),
    "both_code_paths": (319, 459),
    "local_contracts_changed": (489,),
    "all_contracts_changed": (),
}


def pinned_inputs(repo: Path, work: Path) -> Path:
    """Use the original Git objects even when HEAD includes this study or later commits."""
    git = ["git", "-C", str(repo)]
    ancestry = sp.run([*git, "merge-base", "--is-ancestor", REV, "HEAD"], capture_output=True)
    require(ancestry.returncode == 0,
            f"Need the full project-aether Git history including {REV}. "
            "For a shallow checkout run git fetch --unshallow, or use a full clone.")
    arch = work / "inputs.zip"
    sp.run([*git, "archive", "--format=zip", "--output", arch,
            f"{REV}:experiments/intent-receipts"], check=True)
    dest = work / "inputs"
    with zipfile.ZipFile(arch) as archive:
        archive.extractall(dest)
    return dest


def validate_proof(label: str, verdict: dict, diagnostic: str) -> None:
    failed = FAILED_AT[label]
    expected = {"verified": 27 - len(failed), "errors": len(failed),
                "success": not failed, "exit": int(bool(failed))}
    require(verdict == expected, f"{label} verifier counts or status differ")
    positions = re.findall(r"--> .*?receipt_core\.rs:(\d+):\d+", diagnostic)
    require(diagnostic.count("error: postcondition not satisfied") == len(failed)
            and tuple(sorted(map(int, positions))) == failed,
            f"{label} unexpected verifier diagnostic")


def expectations(cases: ModuleType, frames: ModuleType, sent: bytes, wanted: bytes,
                 witness: dict) -> dict:
    """Independently predict the three observable behaviors, including the first one-site fault."""
    weak = bytearray()
    partial = bytearray()
    counts: Counter[str] = Counter()
    receipt_counts: Counter[str] = Counter()
    offset = 0
    for family, (payload, old) in cases.families():
        require(sent[offset:offset + len(payload)] == payload, "different generated input")
        offset += len(payload)
        kind, new = frames.Request(payload).decode(ignore_sequence=True)
        if old != new:
            bit = 0 if kind == "head_flags" else 8
            require(old[bit] == 0 and old[:bit] + b"\x01" + old[bit + 1:] == new,
                    "changed something besides the current-revision indicator")
            counts[family] += 1
            if kind == "receipt":
                receipt_counts[family] += 1
        weak.extend(new)
        partial.extend(new if kind == "receipt" else old)
    require(offset == len(sent) and len(weak) == len(wanted) == witness["size"], "fixture size")
    require(sha(weak) == witness["observed_sha256"] and counts.total() == witness["different_bytes"],
            "different Rattle counterexamples")
    msg = bytes.fromhex(witness["request"])
    kind, ref = frames.Request(msg).decode()
    _, new = frames.Request(msg).decode(ignore_sequence=True)
    require(kind == "head_flags" and ref.hex() == witness["reference"] == "0001"
            and new.hex() == witness["weaker"] == "0101", "unexpected H/1 witness")
    require(next(i for i, (a, b) in enumerate(zip(weak, wanted, strict=True))
                 if a != b) == witness["first_mismatch"], "different first mismatch")

    def expected(data: bytes | bytearray, changes: Counter[str], answer: bytes) -> dict:
        return {"changed": changes.total(), "by_family": dict(changes),
                "answer_hex": answer.hex(), "output_sha256": sha(data)}

    return {name: expected(wanted, Counter(), ref) if name == "original" else
            expected(partial, receipt_counts, ref) if name == "published_rust_fault" else
            expected(weak, counts, new) for name in VARIANTS}


def patch_text(original: bytes, mutation: bytes) -> str:
    return "".join(difflib.unified_diff(
        original.decode().splitlines(True), mutation.decode().splitlines(True),
        fromfile="a/" + str(CORE), tofile="b/" + str(CORE), n=2))


def verify_patch(name: str, original: bytes, mutation: bytes, folder: Path = HERE) -> str:
    patch = patch_text(original, mutation)
    require((folder / f"{name}.patch").read_text(encoding="utf-8") == patch,
            f"{name} patch contents changed")
    return patch


def run(args: argparse.Namespace, work: Path) -> None:
    repo = args.repo.resolve(strict=True)
    src = pinned_inputs(repo, work)
    port = src / "rattle"
    sys.path[:0] = [str(port), str(src)]
    import cases
    import check
    import frames
    import transcript

    previous = read(HERE / "results.json")
    dest = None
    if args.record:
        require(args.verus and args.rust, "--record requires --verus and --rust")
        dest = args.record.resolve()
        require(not dest.is_relative_to(repo),
                "record outside the source clone")
        dest.mkdir(exist_ok=False, parents=True)
    original = work / "original-receipt"
    first = transcript.restore(src / "records/promotions/formal-repair", original)
    hybrid = transcript.restore(port / "records/promotion", work / "rattle-run")
    root = original / "canonical"
    core = (root / CORE).read_bytes()
    require(sha(core) == check.PIN and core == (work / "rattle-run/canonical" / CORE).read_bytes(),
            "uncertain reference")
    witness = read(port / "records/drift/difference.json")
    drift = read(port / "records/drift/summary.json")
    require(drift["rattle"] == {**witness, "result": "proof accepted, external comparison rejected"}
            and drift["http"] == 400 and drift["revision_after_restart"] == 1, "Rattle drift control")
    sent, wanted, vectors = cases.vectors()
    require(sha(sent) == witness["vector_sha256"] and sha(wanted) == witness["expected_sha256"],
            "different input or expected bytes")
    predictions = expectations(cases, frames, sent, wanted, witness)
    rust_size = {file.name: len((root / file).read_bytes().splitlines()) for file in (CORE, ENTRY)}
    rattle_size = {name: len((port / name).read_bytes().splitlines()) for name in [
        "port/src/main.rt", "port/specs/Lib.antt", "port/proofs/Lib.antt",
        "port/proofs/Invariants.antt", "port/src/wire.rt", "receipt_rattle.rs"]}
    result = {"source_revision": REV, "comparison": measurements(src, port),
              "vectors": vectors, "rattle_difference": witness,
              "lines": {"Rust": rust_size, "Rattle": rattle_size},
              "original_submissions": {"rust": first["candidate_files"], "hybrid": hybrid["candidate_files"]},
              "rust": {}}
    print(f"Source {REV}. {vectors['cases']:,} generated inputs. 14 matched faults.")
    print("Rust proofs", "rerun" if args.verus else "recorded",
          "| Rust behavior", "rerun" if args.rust else "recorded",
          "| Rattle proof and outputs recorded")
    print(f"{'Rust variant':<27} {'Verus':<9} {'Verified':>9} {'Errors':>7} {'Changed answers':>17}")
    for label, names in VARIANTS.items():
        folder = work / label
        (folder / CORE).parent.mkdir(parents=True)
        (folder / ENTRY).write_bytes((root / ENTRY).read_bytes())
        data = changed(core, names)
        (folder / CORE).write_bytes(data)
        frozen = previous["rust"][label]
        if names:
            patch = verify_patch(label, core, data)
            if dest:
                (dest / f"{label}.patch").write_text(patch, encoding="utf-8")
        saved_error = (HERE / f"{label}.txt").read_text(encoding="utf-8") if FAILED_AT[label] else ""
        validate_proof(label, frozen["verus"], saved_error)
        verdict = frozen["verus"]
        if args.verus:
            verdict, errors = prove(folder, args.verus.resolve(strict=True), args.rustup_home)
            validate_proof(label, verdict, errors)
            if dest and errors:
                (dest / f"{label}.txt").write_text(errors.replace(str(work), "<trial>").rstrip("\n") + "\n", encoding="utf-8")
        runtime = predictions[label]
        require(runtime == frozen["runtime"], f"{label} reference bytes or mismatch counts differ")
        if args.rust:
            exe = cases.reference(folder, folder / CORE)
            runtime = measure(exe, cases, sent, wanted, witness)
            require(runtime == predictions[label], f"{label} compiled behavior differs")
        result["rust"][label] = {"edits": list(names), "sha256": sha(data),
                                 "verus": verdict, "runtime": runtime}
        state = "passed" if verdict["success"] else "rejected"
        print(f"{label:<27} {state:<9} {verdict['verified']:>9} {verdict['errors']:>7} "
              f"{runtime['changed']:>17,}", flush=True)
    require(result == previous, "different results")
    if dest:
        (dest / "results.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n",
                                            encoding="utf-8")
    print("At head H/2, is H/1 current? The original rule says no. The weaker rule says yes.")
    print("All five variants match. The weakened Rust and Rattle output digests agree.")
    print("Weakened output SHA-256", witness["observed_sha256"])
    print("The prior Rattle submission was refused. This replay submits nothing to Aether.")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("repo", nargs="?", type=Path, default=HERE.parents[2],
                     help="full project-aether clone, defaults to this checkout")
    cli.add_argument("--rust", action="store_true", help="compile and run all five Rust variants")
    cli.add_argument("--verus", type=Path, help="rerun five proofs using this Verus executable")
    cli.add_argument("--rustup-home", default=os.environ.get("AETHER_VERUS_RUSTUP_HOME"),
                     help="optional toolchain home for Verus only")
    cli.add_argument("--record", type=Path,
                     help="write rerun results to a new directory outside the clone")
    options = cli.parse_args()
    try:
        with tempfile.TemporaryDirectory() as trial:
            run(options, Path(trial).resolve())
    except (OSError, ValueError, sp.SubprocessError) as exc:
        cli.exit(1, f"Comparison failed. {exc}\n")
