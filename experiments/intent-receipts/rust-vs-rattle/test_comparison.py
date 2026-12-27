"""Small independent checks for the five Rust controls. No compiler is needed."""

from __future__ import annotations

import gzip
import json
from pathlib import Path
import subprocess as sp
import tempfile
import unittest
from unittest.mock import patch

import compare as replay


class ComparisonTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.work = Path(temp.name).resolve()
        src = replay.pinned_inputs(replay.HERE.parents[2], cls.work)
        with gzip.open(src / "records/promotions/formal-repair/run.json.gz") as stream:
            cls.core = json.load(stream)["canonical/" + replay.CORE.as_posix()].encode()
        cls.saved = replay.read(replay.HERE / "results.json")

    def test_patches_apply_to_the_promoted_source(self) -> None:
        for name, edits in replay.VARIANTS.items():
            with self.subTest(variant=name):
                root = self.work / name
                target = root / replay.CORE
                target.parent.mkdir(parents=True)
                target.write_bytes(self.core)
                if edits:
                    sp.run(["git", "apply", "--no-index", replay.HERE / f"{name}.patch"],
                           cwd=root, check=True)
                self.assertEqual(target.read_bytes(), replay.changed(self.core, edits))
                self.assertEqual(replay.sha(target.read_bytes()), self.saved["rust"][name]["sha256"])

    def test_ambiguous_edits_fail(self) -> None:
        for key in replay.EDITS:
            with self.subTest(site=key):
                with self.assertRaisesRegex(ValueError, "ambiguous"):
                    replay.changed(self.core + self.core, (key,))
                with self.assertRaisesRegex(ValueError, "ambiguous"):
                    replay.changed(b"", (key,))

    def test_changed_patch_is_detected(self) -> None:
        name = "both_code_paths"
        new = replay.changed(self.core, replay.VARIANTS[name])
        (self.work / f"{name}.patch").write_text(replay.patch_text(self.core, new) + "extra\n")
        with self.assertRaisesRegex(ValueError, "patch contents changed"):
            replay.verify_patch(name, self.core, new, self.work)

    def test_failed_checks_are_at_the_right_contracts(self) -> None:
        for name, sites in replay.FAILED_AT.items():
            with self.subTest(variant=name):
                verdict = self.saved["rust"][name]["verus"]
                diagnostic = (replay.HERE / f"{name}.txt").read_text() if sites else ""
                replay.validate_proof(name, verdict, diagnostic)
                with self.assertRaisesRegex(ValueError, "counts or status"):
                    replay.validate_proof(name, {**verdict, "verified": 0}, diagnostic)
                if sites:
                    with self.assertRaisesRegex(ValueError, "diagnostic"):
                        replay.validate_proof(name, verdict, "syntax error")
                    with self.assertRaisesRegex(ValueError, "diagnostic"):
                        replay.validate_proof(name, verdict, diagnostic.replace(f":{sites[0]}:", ":1:"))

    def test_helper_failure_and_outer_failure_are_distinct(self) -> None:
        one = self.saved["rust"]["published_rust_fault"]
        outer = self.saved["rust"]["local_contracts_changed"]
        self.assertEqual(one["verus"], outer["verus"])
        with self.assertRaisesRegex(ValueError, "diagnostic"):
            replay.validate_proof("local_contracts_changed", one["verus"],
                                  (replay.HERE / "published_rust_fault.txt").read_text())
        self.assertEqual(outer["runtime"]["changed"] - one["runtime"]["changed"], 280)

    def test_shallow_history_gives_useful_instructions(self) -> None:
        # A repository with no history also lacks the required receipt snapshot.
        root = self.work / "empty"
        sp.run(["git", "init", "-q", root], check=True)
        with self.assertRaisesRegex(ValueError, "unshallow"):
            replay.pinned_inputs(root, self.work / "unused")

    def test_only_the_contract_changes_in_the_final_step(self) -> None:
        local = replay.changed(self.core, replay.VARIANTS["local_contracts_changed"])
        final = replay.changed(self.core, replay.VARIANTS["all_contracts_changed"])
        self.assertEqual(replay.changed(local, ("selection-contract",)), final)
        rows = self.saved["rust"]
        self.assertFalse(rows["local_contracts_changed"]["verus"]["success"])
        self.assertTrue(rows["all_contracts_changed"]["verus"]["success"])
        self.assertEqual(rows["local_contracts_changed"]["runtime"], rows["all_contracts_changed"]["runtime"])

    def test_recorded_proof_count_cannot_substitute_for_verification(self) -> None:
        # An executable that just exits zero produces no verification report.
        with patch.object(replay.sp, 'run', return_value=sp.CompletedProcess([], 0, b'', b'')):
            with self.assertRaises(json.JSONDecodeError):
                replay.prove(self.work, Path('fake-verus'), None)


if __name__ == "__main__":
    unittest.main()
