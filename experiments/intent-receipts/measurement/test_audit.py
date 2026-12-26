"""Small negative controls for measurement errors. No live service required."""

import json
import unittest

import reference
from audit import check_history, evidence_visible, expected_answer, score, validate_state, winners_for
from protocol import WINNERS, facts, state_hash


class ReaderTests(unittest.TestCase):
    def test_original_prediction_is_retained_and_deviation_is_scoped(self):
        event = {"kind": "attempt", "label": "replacement", "state": {"crdt": True}}
        state = {"versions": []}
        self.assertEqual(WINNERS["replacement"], ["new"])
        self.assertEqual(winners_for(event), [])
        self.assertEqual(expected_answer(event, "new", state), facts(False, reason="conflict"))
        self.assertEqual(expected_answer(event, "old", state), facts(False, reason="superseded"))
        event["state"]["crdt"] = False
        self.assertEqual(winners_for(event), ["new"])
        self.assertEqual(expected_answer(event, "new", {"versions": [{}]}), facts(True, 1))

    def test_partial_batch(self):
        output = {"success": True, "included_proposals": ["a"], "excluded_proposals": ["b"],
                  "new_head_sequence": 9, "message": "Promotion successful."}
        raw = [{"body": json.dumps(output)}]
        self.assertEqual(reference.read("attempt", "a", raw), facts(True, 9))
        losing = reference.read("attempt", "b", raw)
        self.assertFalse(losing["included"])
        self.assertIsNone(losing["revision"])
        self.assertFalse(score(losing, facts(False, reason="superseded"))["complete"])
        self.assertTrue(score(facts(True, 9), losing)["false_success"])

    def test_old_revision_and_truncated_window(self):
        versions = [{"included_proposals": '["a2"]', "to_head_sequence": 3},
                    {"included_proposals": '["a"]', "to_head_sequence": 2}]
        raw = [{"body": json.dumps({"promotions": versions})}, {"body": '{"proposals":[]}'}]
        self.assertEqual(reference.read("lookup", "a", raw), facts(True, 2))
        self.assertTrue(score(facts(True, 3), facts(True, 2))["wrong_revision"])
        missing = reference.read("lookup", "gone", raw)
        self.assertEqual(missing, facts(None, reason="unknown"))
        self.assertFalse(score(missing, facts(True, 1))["complete"])

    def test_no_pending_is_attempt_scoped(self):
        output = {"success": False, "included_proposals": [], "excluded_proposals": ["a"],
                  "new_head_sequence": 5, "message": "No pending proposals found to promote."}
        raw = [{"body": json.dumps(output)}]
        self.assertEqual(reference.read("attempt", "a", raw), facts(False, reason="no_pending"))


class StateTests(unittest.TestCase):
    def setUp(self):
        files = {"first.txt": "first\n"}
        self.version = {
            "parent": 0, "sequence": 1, "promotion": "p", "head": "h",
            "included": ["a"], "excluded": [], "files": files, "hash": state_hash(files),
            "policy": 1.0, "score": 0.9, "evidence": {"gate": "PASS"},
        }
        self.state = {"crdt": False, "sequence": 1, "counts": [1, 1, 1], "head": "h",
                      "proposals": [["a", "PROMOTED"]], "versions": [self.version],
                      "events": [], "gates": []}

    def verify(self):
        return validate_state(self.state, {"a": "first"}, "scalar")

    def test_changed_snapshot_with_fresh_digest(self):
        self.verify()
        self.version["files"]["first.txt"] = "different\n"
        self.version["hash"] = state_hash(self.version["files"])
        with self.assertRaisesRegex(ValueError, "snapshot contents"):
            self.verify()

    def test_missing_head_and_status_mismatch(self):
        self.state["counts"][0] = 0
        with self.assertRaisesRegex(ValueError, "linkage"):
            self.verify()
        self.state["counts"][0] = 1
        self.state["proposals"][0][1] = "PENDING"
        with self.assertRaisesRegex(ValueError, "membership/status"):
            self.verify()

    def test_evidence_for_another_attempt_is_insufficient(self):
        row = {"id": "p", "evidence": '{"gate":"PASS"}'}
        event = {"label": "single", "state": self.state, "full": [{"body": json.dumps(row)}]}
        self.assertTrue(evidence_visible(event))
        row["id"] = "elsewhere"
        event["full"] = [{"body": json.dumps(row)}]
        self.assertFalse(evidence_visible(event))

    def test_lost_evidence(self):
        row = {"id": "p", "to_head_id": "h", "to_head_sequence": 1,
               "included_proposals": '["a"]', "excluded_proposals": "[]", "evidence": "{}"}
        response = {"status": 200, "body": json.dumps({"promotions": [row]})}
        with self.assertRaisesRegex(ValueError, "evidence mismatch"):
            check_history({"history": response, "state": self.state})


if __name__ == "__main__":
    unittest.main()
