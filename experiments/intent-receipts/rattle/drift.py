"""Post hoc control. Change the definition and the code, preserving the external reference."""
from __future__ import annotations

from pathlib import Path
import subprocess as sp
import tempfile

import cases
import check
import native
import transport

SPEC = "aether_rattle/port/specs/Lib.antt"
BEFORE = "current present head seq row n = present && equal head row && eqb seq n"
AFTER = "current present head seq row n = present && equal head row"


def change(text):
    native.require(text.count(BEFORE) == 1, "wrong current specification")
    return text.replace(BEFORE, AFTER)


def witness():
    # The identifier matches but the row is from a previous sequence.
    request = b"\x02" + cases.optional(b"H") + cases.word(2) + cases.blob(b"H") + cases.word(1) + b"\x01"
    return request, b"\x00\x01"


def run(out, config):
    root = out / "input/source"
    spec = root / SPEC
    spec.write_text(change(spec.read_text()))
    manifest = native.read(out / "input/changes.json")
    manifest[SPEC] = native.digest(spec)
    native.write(out / "input/changes.json", manifest)
    checked = out / "changed"
    report = transport.build(config, root / "aether_rattle/port", checked)
    native.require(report["exit"] == 0, "the weaker definition did not verify")
    program = transport.install(config, checked, out / "bin")
    msg, expected = witness()
    with tempfile.TemporaryDirectory() as d:
        path = Path(d).resolve()
        rust = cases.reference(path, root / check.CORE)
        cases.check_run(rust, msg, expected)
    observed = sp.check_output([program], input=msg, timeout=30)
    native.require(observed == b"\x01\x01", "the witness did not distinguish the policies")
    sent, oracle, stats = cases.vectors()
    result = sp.check_output([program], input=sent, timeout=180)
    native.require(len(result) == len(oracle) and result != oracle, "expected a behavioral difference")
    first = next(i for i, (x, y) in enumerate(zip(result, oracle, strict=True)) if x != y)
    mismatches = sum(x != y for x, y in zip(result, oracle, strict=True))
    data = {"request": msg.hex(), "reference": expected.hex(), "weaker": observed.hex(),
            "vector_sha256": stats["input_sha256"], "expected_sha256": stats["expected_sha256"],
            "observed_sha256": cases.sha(result), "first_mismatch": first,
            "different_bytes": mismatches, "size": len(oracle)}
    native.write(out / "difference.json", data)
    print("weaker definition and code built;", mismatches, "bytes differ", flush=True)


def audit(out, report, stderr):
    sample = native.read(out / "difference.json")
    request, expected = witness()
    native.require(sample["request"] == request.hex() and sample["reference"] == expected.hex()
                   and sample["weaker"] == "0101", "unexpected drift witness")
    native.require(report["exit"] == 0 and report["outputs"]["receipt"] == report["outputs"]["receipt.verdict"]
                   and not report["axiom_file"] and report["log_sha256"] == native.digest(out / "changed/build.log"),
                   "missing successful build with changed definition")
    message = (f"ValueError: receipt-engine disagrees at byte {sample['first_mismatch']}, "
               f"received {sample['size']} bytes")
    native.require(stderr.strip().endswith(message), "wrong reason for refusal")
    native.require(sample["observed_sha256"] != sample["expected_sha256"]
                   and 0 < sample["different_bytes"] <= sample["size"], "missing difference")
    return {"result": "proof accepted, external comparison rejected", **sample}
