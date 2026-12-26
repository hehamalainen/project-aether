"""Negative checks for the replay and its deliberate-fault classification."""
from __future__ import annotations

import gzip
import json
from pathlib import Path
import tempfile
import unittest

import boundary
import cases
import challenge
import drift
import frames
import mutate
import native
import verify

R = Path(__file__).resolve().parent / "records"


class ReplayTests(unittest.TestCase):
    def test_false_success_and_build_errors_do_not_score(self):
        entry = verify.unpack(R / "faults.json.gz")["fault05"]
        log = entry["log"]
        self.assertEqual(challenge.classify(log, 1, "is_current")["result"], "proof rejected")
        for text, code, name in [(log, 0, "is_current"), (log, 1, "head_flags"),
                                 (log + "\nerror: parse error\n", 1, "is_current"),
                                 ("error: undefined name\n", 1, "is_current"),
                                 (log, 127, "is_current")]:
            with self.subTest(code=code, name=name):
                self.assertNotEqual(challenge.classify(text, code, name)["result"], "proof rejected")

    def test_tampered_logs_and_output_hashes(self):
        data = verify.unpack(R / "promotion/checked.json.gz")
        report = data["report"]
        files = native.sources(mutate.PORT)
        with self.assertRaises(ValueError):
            verify.report_ok(report, data["log"] + "edited", files)
        with self.assertRaises(ValueError):
            verify.report_ok({**report, "axiom_file": True}, data["log"], files)
        report["outputs"]["receipt.verdict"] = "0" * 64
        with self.assertRaises(ValueError):
            verify.report_ok(report, data["log"], files)

    def test_missing_and_duplicate_fault_sites(self):
        src = (mutate.PORT / "src/main.rt").read_text()
        for i in range(1, len(mutate.FAULTS) + 1):
            with self.assertRaises(ValueError):
                mutate.challenge(src + src, i)
            with self.assertRaises(ValueError):
                mutate.challenge("", i)
            self.assertNotEqual(mutate.challenge(src, i), src)

    def test_binary_frames_reject_ambiguity(self):
        request, expected = drift.witness()
        self.assertEqual(frames.Request(request).decode()[1], expected)
        self.assertEqual(frames.Request(request).decode(ignore_sequence=True)[1], b"\x01\x01")
        for raw in (request[:-1], request + b"!", request[:-1] + b"\x02", b"\x03",
                    b"\x01" + b"\xff" * 8, b"\x02\x00" + cases.blob(b"H")):
            with self.assertRaises(ValueError):
                frames.Request(raw).decode()

    def test_wrong_service_answer(self):
        trace = verify.unpack(R / "observations/frames.json.gz")
        trace[0][1] = "ff"
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "changed.json.gz"
            path.write_bytes(gzip.compress(json.dumps(trace).encode()))
            with self.assertRaisesRegex(ValueError, "mismatched captured response"):
                frames.verify(path)

    def test_fallback_or_changed_head_is_a_failure(self):
        source = R / "observations/boundary.json"
        for field in ("absent", "malformed"):
            data = native.read(source)
            data[field] = data["restored"]
            with self.assertRaises((ValueError, AssertionError)):
                boundary.verify(data)
        data = native.read(source)
        data["after"]["sequence"] += 1
        with self.assertRaises((ValueError, AssertionError)):
            boundary.verify(data)


if __name__ == "__main__":
    unittest.main()
