"""Offline demonstration of the two first failures at step 3. No agent credentials needed."""

import argparse
import json
from pathlib import Path
import subprocess
import tempfile

from support import assemble, complete, hints, locked, sha
from synthesize import search


ROOT = Path(__file__).resolve().parent


def require(ok, message):
    if not ok:
        raise ValueError(message)


def candidates(name, row):
    source = (ROOT / (name + ".rs")).read_text()
    require(sha(source) == row["failed"], "changed input")
    parent, sep, _ = source.partition("\nverus! {\npub open spec fn s_spend(")
    require(sep and "pub fn spend(" not in parent, "no spend boundary")
    program, sep, refs = source.partition("\npub mod locked_codex {")
    require(sep and "pub mod locked_gemini {" in refs, "missing references")
    suffix = sep + refs
    original = row["draft"]
    require(sha(locked(original)) == row["assertion_source"], "draft changed")
    require(assemble(parent, 3, original) == program, "draft mismatch")
    rejected = [source]
    for hint in hints(parent):
        if hint not in original.get("proof", ""):
            rejected.append(assemble(parent, 3, original, hint) + suffix)
    require([sha(v) for v in rejected] == row["attempted"], "previous hints changed")
    meta, fixed = next(search(parent, 3, False, original, {sha(locked(original))}))
    require(meta["rule"] == row["rule"], "rule mismatch")
    lines = meta["assertions"]["spend"]
    require(fixed == dict(original, proof="\n".join(lines)), "non-proof edit")
    verified = assemble(parent, 3, fixed) + suffix
    require(sha(verified) == row["verified"], "proof digest changed")
    proof = "proof {\n" + fixed["proof"] + "\n}\n"
    require(verified.replace(proof, "", 1) == source, "program or specification changed")
    print(name, "generated", *lines, sep="\n")
    for n, submitted in enumerate(rejected):
        yield ("original" if not n else f"prior-hint-{n}", submitted, False)
    yield "local", verified, True
    # Post-run check. Neither variant affected the live calls or their scores.
    require(len(lines) == 3, "unexpected size of product proof")
    yield (
        "only-input-bounds",
        assemble(parent, 3, dict(original, proof="\n".join(lines[:2]))) + suffix,
        False,
    )
    yield "product-only", assemble(parent, 3, dict(original, proof=lines[-1])) + suffix, True
    for tag, edit in (
        ("false-assertion", dict(proof="assert(false);\n" + fixed["proof"])),
        ("wrong-code", dict(body="0u8")),
        ("wrong-code-and-spec", dict(body="0u8", spec="0")),
    ):
        yield tag, assemble(parent, 3, dict(fixed, **edit)) + suffix, False


def verify(binary, label, source, expected):
    with tempfile.TemporaryDirectory() as work:
        path = Path(work) / "candidate.rs"
        path.write_text(source)
        job = subprocess.run(
            [
                binary,
                "--no-cheating",
                "--compile",
                "--output-json",
                "--crate-type=lib",
                "--crate-name",
                "series",
                "candidate.rs",
            ],
            cwd=work,
            capture_output=True,
            text=True,
            timeout=120,
        )
        require(path.read_text() == source, "input changed during verification")
        try:
            report = json.loads(job.stdout)
            result = report["verification-results"]
        except (ValueError, KeyError) as error:
            raise RuntimeError(job.stderr[-1200:]) from error
        lib = path.with_name("libseries.rlib")
        if expected:
            require(
                job.returncode == 0
                and lib.is_file()
                and lib.stat().st_size > 0
                and complete(report, 3),
                job.stderr,
            )
            print("  ", label, "accepted", result["verified"], "verified, 0 errors")
        else:
            require(
                job.returncode != 0
                and result["errors"] > 0
                and result.get("is-verifying-entire-crate")
                and not result["success"]
                and not result["encountered-vir-error"]
                and not lib.exists(),
                "expected proof rejection for " + label + " " + job.stderr,
            )
            if label == "wrong-code-and-spec":
                require("bind_spend" in job.stderr, "expected reference mismatch")
            if label == "original":
                require(
                    "possible arithmetic underflow/overflow" in job.stderr,
                    "unexpected failure mode",
                )
            print("  ", label, "rejected")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--verus",
        type=Path,
        help="Path to a local Verus binary. Omit to check reconstruction only.",
    )
    cli.add_argument(
        "--emit", type=Path, help="Write the proof-annotated programs to a new directory."
    )
    args = cli.parse_args()
    fixture = json.loads((ROOT / "cases.json").read_text())
    core = (ROOT / "synthesize.py").read_text()
    require(
        sha(core[core.index("MAX_BYTE =") :]) == fixture["search_core_sha256"], "search changed"
    )
    require(set(fixture["programs"]) == {"r1", "r2"}, "missing case")
    if args.emit:
        args.emit.mkdir(parents=True, exist_ok=False)
    for name, row in fixture["programs"].items():
        for label, program, expected in candidates(name, row):
            if args.emit and label == "local":
                (args.emit / (name + ".rs")).write_text(program)
            if args.verus:
                verify(args.verus.expanduser().absolute(), label, program, expected)
    print(
        "Both Verus replays passed."
        if args.verus
        else "Reconstruction passed. Supply --verus to run the prover."
    )


if __name__ == "__main__":
    main()
