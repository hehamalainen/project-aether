"""Negative checks on the archived promotion. No database or verifier needed."""

import json
from pathlib import Path
import tempfile
import unittest

from transcript import KIT, restore, summary


class ArchivedReceipt(unittest.TestCase):
    arm = "resolved"

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.run_dir = Path(folder.name).resolve() / "run"
        self.original = restore(KIT / "records/promotions" / self.arm, self.run_dir)
        self.audit = self.run_dir / "audit" / self.original["snapshot"]

    def reject_change(self, path, transform):
        before = path.read_bytes()
        modified = transform(before)
        self.assertNotEqual(before, modified)
        path.write_bytes(modified)
        with self.assertRaises((ValueError, KeyError)):
            summary(self.run_dir)

    def test_intent(self):
        self.reject_change(self.run_dir / "intent.txt", lambda value: value + b" except tomorrow")

    def test_specification(self):
        self.reject_change(self.run_dir / "candidate/SPEC.md", lambda value: value + b"\n")

    def test_download(self):
        self.reject_change(self.run_dir / "canonical/aether-rs/crates/services/src/receipt_core.rs",
                           lambda value: value.replace(b"landing.is_none()", b"true"))

    def test_admission_report(self):
        self.reject_change(self.audit / "verus.json", lambda value: value + b" ")

    def test_test_result(self):
        self.reject_change(self.audit / "test-0.stdout", lambda value: value + b"fixture")

    def test_request_body(self):
        self.reject_change(self.run_dir / "http/feature.request", lambda value: value + b"\n")

    def test_database_head(self):
        def advance(raw):
            obj = json.loads(raw)
            obj["repo"]["sequence"] += 1
            return json.dumps(obj).encode()

        self.reject_change(self.run_dir / "postgres.json", advance)

    def test_verified_function(self):
        from gate import check_report
        original = json.loads((self.audit / "verus.json").read_bytes())
        required = json.loads((self.run_dir / "plan.json").read_bytes())["required"]
        del original["func-details"][required[-1]]
        with self.assertRaises(ValueError):
            check_report(original, required)


class RepairedReceipt(ArchivedReceipt):
    arm = "formal-repair"


if __name__ == "__main__":
    unittest.main()
